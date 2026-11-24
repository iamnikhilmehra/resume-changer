import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Path, Query, Request
from fastapi.responses import FileResponse
from sqlalchemy import select, update
from sqlalchemy.orm import Session, defer, selectinload

from app import making, resumes
from app.api.common import Body, Ctx, CurrentUser, Db, Out, Page, Paging, Title, get_user, paginate
from app.api.task_routes import ExportFormat, TaskResponse, task_out
from app.content.models import Long, ResumeContent
from app.context import AppContext
from app.errors import invalid, not_found, stale_rev
from app.models import JobDescription, Resume, ResumeVersion, Task, Template
from app.storage import file_url
from app.tasks import handlers, queue
from app.templates import BY_ID

router = APIRouter()

RenderMode = Literal["template", "original_file"]
VersionNumber = Annotated[int, Path(ge=1, le=1_000_000)]


# --- templates


class TemplateOut(Out):
    id: uuid.UUID
    name: str
    description: str
    kind: Literal["builtin", "private"]
    thumbnail_url: str
    preview_pdf_url: str
    author: str | None
    license: str | None
    source_url: str | None


class TemplateResponse(Out):
    template: TemplateOut


class TemplateList(Out):
    items: list[TemplateOut]
    next_cursor: None = None


def template_out(template: Template) -> TemplateOut:
    return TemplateOut(
        id=template.id,
        name=template.name,
        description=template.description,
        kind=template.kind,
        thumbnail_url=f"/api/v1/templates/{template.id}/thumbnail.png",
        preview_pdf_url=f"/api/v1/templates/{template.id}/preview.pdf",
        author=template.author,
        license=template.license,
        source_url=template.source_url,
    )


@router.get("/templates", tags=["Templates"])
def list_templates(
    request: Request, db: Db, scope: Annotated[Literal["builtin", "mine"], Query()] = "builtin"
) -> TemplateList:
    query = select(Template).order_by(Template.position, Template.created_at)
    if scope == "mine":
        query = query.where(Template.owner_id == get_user(request, db).id)
    else:
        query = query.where(Template.id.in_(BY_ID))
    return TemplateList(items=[template_out(t) for t in db.scalars(query)])


@router.get("/templates/{template_id}", tags=["Templates"])
def get_template(template_id: uuid.UUID, request: Request, db: Db) -> TemplateResponse:
    template = db.get(Template, template_id)
    if template is None or (template.owner_id and template.owner_id != get_user(request, db).id):
        raise not_found("This template")
    return TemplateResponse(template=template_out(template))


@router.get("/templates/{template_id}/thumbnail.png", tags=["Templates"], response_class=FileResponse)
def get_template_thumbnail(template_id: uuid.UUID) -> FileResponse:
    return _asset(template_id, "thumbnail", "image/png")


@router.get("/templates/{template_id}/preview.pdf", tags=["Templates"], response_class=FileResponse)
def get_template_preview(template_id: uuid.UUID) -> FileResponse:
    return _asset(template_id, "preview", "application/pdf")


def _asset(template_id: uuid.UUID, name: Literal["thumbnail", "preview"], media_type: str) -> FileResponse:
    template = BY_ID.get(template_id)
    if template is None:
        raise not_found("This template")
    path = template.thumbnail if name == "thumbnail" else template.preview
    return FileResponse(
        path,
        media_type=media_type,
        headers={"Content-Disposition": "inline", "Cache-Control": "public, max-age=3600"},
    )


# --- resumes

# For lists: leave out the large columns, and get all jobs in one query.
JOB_NAMES = (JobDescription.id, JobDescription.company, JobDescription.role_title)
LIGHT = (
    defer(Resume.working_content),
    defer(Resume.source_content),
    defer(Resume.source_map),
    selectinload(Resume.job).load_only(*JOB_NAMES),
)


class JobRef(Out):
    id: uuid.UUID
    company: str | None
    role_title: str | None


class KeepLook(Out):
    available: bool
    reason: str | None


class WorkingCopy(Out):
    content: ResumeContent
    render_mode: RenderMode
    template_id: uuid.UUID | None
    keep_look: KeepLook
    rev: int
    has_unsaved_changes: bool
    updated_at: datetime


class ResumeSummary(Out):
    id: uuid.UUID
    title: str
    kind: Literal["base", "tailored"]
    base_resume_id: uuid.UUID | None
    job: JobRef | None
    latest_version: int
    thumbnail_url: str | None
    archived: bool
    created_at: datetime
    updated_at: datetime


class ResumeOut(ResumeSummary):
    working: WorkingCopy


class ResumeResponse(Out):
    resume: ResumeOut


class WorkingResponse(Out):
    working: WorkingCopy


class VersionOut(Out):
    number: int
    origin: Literal["import", "manual", "tailoring", "restore"]
    note: str | None
    render_mode: RenderMode
    template_id: uuid.UUID | None
    available_formats: list[ExportFormat]
    page_count: int | None
    content: ResumeContent | None
    created_at: datetime


class VersionResponse(Out):
    version: VersionOut


class NewResume(Body):
    title: Title
    template_id: uuid.UUID


class ResumeChanges(Body):
    title: Title = ""
    archived: bool = False


class TitleBody(Body):
    title: Title


class WorkingBody(Body):
    content: ResumeContent
    render_mode: RenderMode
    template_id: uuid.UUID | None
    rev: int


class RevBody(Body):
    rev: int


class NoteBody(Body):
    note: Long | None = None


class ExportBody(Body):
    format: ExportFormat


def _summary_values(resume: Resume) -> dict[str, Any]:
    return {
        "id": resume.id,
        "title": resume.title,
        "kind": resume.kind,
        "base_resume_id": resume.base_resume_id,
        "job": JobRef.model_validate(resume.job) if resume.job else None,
        "latest_version": resume.latest_version,
        "thumbnail_url": file_url(resume.thumbnail_file_id),
        "archived": resume.archived,
        "created_at": resume.created_at,
        "updated_at": resume.updated_at,
    }


def resume_out(resume: Resume) -> ResumeOut:
    return ResumeOut(**_summary_values(resume), working=working_out(resume))


def working_out(resume: Resume) -> WorkingCopy:
    return WorkingCopy.model_validate(resumes.working_out(resume))


def version_out(ctx: AppContext, version: ResumeVersion, *, with_content: bool) -> VersionOut:
    return VersionOut(
        number=version.number,
        origin=version.origin,
        note=version.note,
        render_mode=version.render_mode,
        template_id=version.template_id,
        available_formats=making.available_formats(ctx, version.render_mode),
        page_count=version.page_count,
        content=version.content if with_content else None,
        created_at=version.created_at,
    )


def answer(db: Session, resume: Resume) -> ResumeResponse:
    """Save, then answer with what the database now holds."""
    db.commit()
    db.refresh(resume)
    return ResumeResponse(resume=resume_out(resume))


@router.get("/resumes", tags=["Resumes"])
def list_resumes(
    user: CurrentUser,
    db: Db,
    page: Paging,
    archived: Annotated[bool | None, Query()] = None,
    kind: Annotated[Literal["base", "tailored"] | None, Query()] = None,
) -> Page[ResumeSummary]:
    query = select(Resume).where(Resume.user_id == user.id).options(*LIGHT)
    if archived is not None:
        query = query.where(Resume.archived == archived)
    if kind is not None:
        query = query.where(Resume.kind == kind)
    return paginate(db, query, page, Resume.updated_at, Resume.id, lambda r: ResumeSummary(**_summary_values(r)))


@router.post("/resumes", status_code=201, tags=["Resumes"])
def create_resume(body: NewResume, user: CurrentUser, db: Db) -> ResumeResponse:
    return answer(db, resumes.create_blank(db, user, body.title, body.template_id))


@router.get("/resumes/{resume_id}", tags=["Resumes"])
def get_resume(resume_id: uuid.UUID, user: CurrentUser, db: Db) -> ResumeResponse:
    return ResumeResponse(resume=resume_out(resumes.get_owned(db, user, resume_id)))


@router.patch("/resumes/{resume_id}", tags=["Resumes"])
def update_resume(resume_id: uuid.UUID, body: ResumeChanges, user: CurrentUser, db: Db) -> ResumeResponse:
    resume = resumes.get_owned(db, user, resume_id)
    for name in body.model_fields_set:
        setattr(resume, name, getattr(body, name))
    return answer(db, resume)


@router.delete("/resumes/{resume_id}", status_code=204, tags=["Resumes"])
def delete_resume(resume_id: uuid.UUID, user: CurrentUser, db: Db) -> None:
    db.delete(resumes.get_owned(db, user, resume_id))
    db.commit()


@router.post("/resumes/{resume_id}/duplicate", status_code=201, tags=["Resumes"])
def duplicate_resume(resume_id: uuid.UUID, body: TitleBody, user: CurrentUser, db: Db) -> ResumeResponse:
    return answer(db, resumes.duplicate(db, resumes.get_owned(db, user, resume_id), body.title))


@router.put("/resumes/{resume_id}/working", tags=["Resumes"])
def save_working_copy(resume_id: uuid.UUID, body: WorkingBody, user: CurrentUser, db: Db) -> WorkingResponse:
    resume = resumes.get_owned(db, user, resume_id, lock=True)
    resumes.save_working(db, resume, body.rev, body.content, body.render_mode, body.template_id)
    db.commit()
    db.refresh(resume)
    return WorkingResponse(working=working_out(resume))


@router.post("/resumes/{resume_id}/preview", status_code=202, tags=["Resumes"])
def make_preview(resume_id: uuid.UUID, body: RevBody, user: CurrentUser, ctx: Ctx, db: Db) -> TaskResponse:
    resume = resumes.get_owned(db, user, resume_id)
    if body.rev != resume.working_rev:
        raise stale_rev(resumes.working_out(resume))
    db.execute(
        update(Task)
        .where(
            Task.user_id == user.id,
            Task.kind == "preview",
            Task.status == "queued",
            Task.payload["resume_id"].astext == str(resume.id),
        )
        .values(
            status="failed",
            error={
                "code": "superseded",
                "message": "A newer preview has replaced this one.",
                "request_id": uuid.uuid4().hex,
            },
        )
        .execution_options(synchronize_session=False)
    )
    made = making.find(db, ctx, resumes.working_design(resume), "pdf")
    if made and resume.thumbnail_file_id:
        before = handlers.latest_page_count(db, resume)
        task = queue.already_done(db, user.id, "preview", handlers.preview_result(resume.working_rev, made, before))
    else:
        payload = {"resume_id": str(resume.id), "rev": resume.working_rev}
        task = queue.enqueue(db, user.id, "preview", payload)
    db.commit()
    db.refresh(task)
    return TaskResponse(task=task_out(task))


# --- versions


@router.get("/resumes/{resume_id}/versions", tags=["Versions"])
def list_versions(resume_id: uuid.UUID, user: CurrentUser, ctx: Ctx, db: Db, page: Paging) -> Page[VersionOut]:
    resume = resumes.get_owned(db, user, resume_id)
    query = select(ResumeVersion).where(ResumeVersion.resume_id == resume.id).options(defer(ResumeVersion.content))
    return paginate(
        db,
        query,
        page,
        ResumeVersion.number,
        ResumeVersion.id,
        lambda v: version_out(ctx, v, with_content=False),
    )


@router.post("/resumes/{resume_id}/versions", status_code=201, tags=["Versions"])
def save_version(resume_id: uuid.UUID, body: NoteBody, user: CurrentUser, ctx: Ctx, db: Db) -> VersionResponse:
    resume = resumes.get_owned(db, user, resume_id, lock=True)
    version = resumes.save_version(db, resume, "manual", body.note)
    db.commit()
    db.refresh(version)
    return VersionResponse(version=version_out(ctx, version, with_content=True))


@router.get("/resumes/{resume_id}/versions/{number}", tags=["Versions"])
def get_version(resume_id: uuid.UUID, number: VersionNumber, user: CurrentUser, ctx: Ctx, db: Db) -> VersionResponse:
    version = resumes.get_version(db, resumes.get_owned(db, user, resume_id), number)
    return VersionResponse(version=version_out(ctx, version, with_content=True))


@router.post("/resumes/{resume_id}/versions/{number}/restore", tags=["Versions"])
def restore_version(resume_id: uuid.UUID, number: VersionNumber, user: CurrentUser, db: Db) -> ResumeResponse:
    resume = resumes.get_owned(db, user, resume_id, lock=True)
    resumes.restore(db, resume, number)
    return answer(db, resume)


@router.post("/resumes/{resume_id}/versions/{number}/exports", status_code=202, tags=["Versions"])
def export_version(
    resume_id: uuid.UUID, number: VersionNumber, body: ExportBody, user: CurrentUser, ctx: Ctx, db: Db
) -> TaskResponse:
    resume = resumes.get_owned(db, user, resume_id)
    version = resumes.get_version(db, resume, number)
    if body.format not in making.available_formats(ctx, version.render_mode):
        raise invalid("format", "This version is not available in that format.")
    payload = {"resume_id": str(resume.id), "number": number, "format": body.format}
    task = queue.enqueue(db, user.id, "export", payload)
    db.commit()
    db.refresh(task)
    return TaskResponse(task=task_out(task))
