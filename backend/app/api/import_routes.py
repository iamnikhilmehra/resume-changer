import json
import re
import uuid
from datetime import datetime
from pathlib import PurePath
from typing import Annotated, Literal

from fastapi import APIRouter, Header, Query, UploadFile
from pydantic import AfterValidator, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, defer

from app import accounts, resumes
from app.api.common import Body, Ctx, CurrentUser, Db, Out, Page, Paging, Title, paginate
from app.api.resume_routes import KeepLook, RenderMode, ResumeResponse, answer
from app.api.task_routes import ErrorOut, TaskOut, task_out
from app.content.models import ResumeContent, Target, many_lines, one_line
from app.context import AppContext
from app.documents.upload import check_upload
from app.errors import ApiError, not_found, stale_rev, wrong_state
from app.idempotency import once
from app.making import MEDIA_TYPES
from app.models import Import, ResumeVersion, Task, User
from app.storage import file_url, save_file
from app.tasks import queue

router = APIRouter(tags=["Imports"])

IdempotencyHeader = Annotated[str | None, Header(alias="Idempotency-Key", max_length=200)]
UPLOAD_TYPES = MEDIA_TYPES | {
    "doc": "application/msword",
    "tex": "text/x-tex",
    "zip": "application/zip",
}


class ImportSource(Out):
    kind: Literal["docx", "doc", "pdf", "tex", "zip", "summary"]
    filename: str | None
    size_bytes: int | None


class ReviewFlag(Out):
    id: uuid.UUID
    target: Target
    reason: Literal["unsure", "missing", "unreadable"]
    message: str


class ImportOut(Out):
    id: uuid.UUID
    status: Literal["processing", "needs_review", "confirmed", "failed"]
    source: ImportSource
    task_id: uuid.UUID
    content: ResumeContent | None
    rev: int
    flags: list[ReviewFlag]
    original_preview_url: str | None
    keep_look: KeepLook
    resume_id: uuid.UUID | None
    error: ErrorOut | None
    created_at: datetime


class ImportResponse(Out):
    item: ImportOut = Field(serialization_alias="import")


class ImportStarted(Out):
    import_id: uuid.UUID
    task: TaskOut


class RevResponse(Out):
    rev: int


def _summary(text: str) -> str:
    text = many_lines(text).strip()
    if not 100 <= len(text) <= 10_000:
        raise ValueError("Write between 100 and 10,000 characters.")
    return text


class SummaryBody(Body):
    summary_text: Annotated[str, Field(max_length=20_000), AfterValidator(_summary)]
    template_id: uuid.UUID


class ContentBody(Body):
    content: ResumeContent
    rev: int


class ConfirmBody(Body):
    title: Title
    render_mode: RenderMode
    template_id: uuid.UUID | None


def import_out(item: Import, *, with_content: bool = True) -> ImportOut:
    return ImportOut(
        id=item.id,
        status=item.status,
        source=ImportSource(kind=item.source_kind, filename=item.source_filename, size_bytes=item.source_size),
        task_id=item.task_id,
        content=item.content if with_content else None,
        rev=item.rev,
        flags=item.flags or [],
        original_preview_url=file_url(item.preview_file_id),
        keep_look=KeepLook(available=item.source_map is not None, reason=item.keep_look_reason),
        resume_id=item.resume_id,
        error=item.error,
        created_at=item.created_at,
    )


def get_owned(db: Session, user: User, import_id: uuid.UUID, *, lock: bool = False) -> Import:
    query = select(Import).where(Import.id == import_id, Import.user_id == user.id)
    item = db.scalar(query.with_for_update(key_share=True) if lock else query)
    if item is None:
        raise not_found("This import")
    return item


def _start(db: Session, ctx: AppContext, user: User, item: Import) -> dict[str, str]:
    """Queue the reading, and use one of the month's imports."""
    item.id = uuid.uuid4()
    task = queue.enqueue(db, user.id, "import", {"import_id": str(item.id)})
    accounts.spend_usage(db, user, "import", ctx.settings.monthly_imports, task.id)
    item.task_id = task.id
    db.add(item)
    db.flush()
    return {"import_id": str(item.id), "task_id": str(task.id)}


def _started(db: Session, made: dict[str, str]) -> ImportStarted:
    db.commit()
    task = db.get_one(Task, uuid.UUID(made["task_id"]))
    db.refresh(task)
    return ImportStarted(import_id=uuid.UUID(made["import_id"]), task=task_out(task))


@router.post("/imports", status_code=202)
def upload_resume(
    file: UploadFile, user: CurrentUser, ctx: Ctx, db: Db, key: IdempotencyHeader = None
) -> ImportStarted:
    limit = ctx.settings.max_upload_bytes
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise ApiError(413, "file_too_large", f"Files can be up to {limit // (1024 * 1024)} MB.")
    name = one_line(PurePath((file.filename or "").replace("\\", "/")).name)
    name = re.sub(r"\s+", " ", name).strip()[-200:]
    kind = check_upload(name, data)

    def create() -> dict[str, str]:
        stored = save_file(db, ctx.storage, user.id, data, name, UPLOAD_TYPES[kind])
        item = Import(
            user_id=user.id,
            source_kind=kind,
            source_filename=name,
            source_size=len(data),
            file_id=stored.id,
        )
        return _start(db, ctx, user, item)

    return _started(db, once(db, user.id, "imports", key, data + name.encode(), create))


@router.post("/imports/from-summary", status_code=202)
def start_from_summary(
    body: SummaryBody, user: CurrentUser, ctx: Ctx, db: Db, key: IdempotencyHeader = None
) -> ImportStarted:
    template_id = resumes.check_template(db, user.id, body.template_id)

    def create() -> dict[str, str]:
        item = Import(
            user_id=user.id,
            source_kind="summary",
            summary_text=body.summary_text,
            template_id=template_id,
        )
        return _start(db, ctx, user, item)

    request = json.dumps([body.summary_text, str(template_id)]).encode()
    return _started(db, once(db, user.id, "imports/from-summary", key, request, create))


@router.get("/imports")
def list_imports(
    user: CurrentUser,
    db: Db,
    page: Paging,
    status: Annotated[Literal["processing", "needs_review", "confirmed", "failed"] | None, Query()] = None,
) -> Page[ImportOut]:
    query = (
        select(Import)
        .where(Import.user_id == user.id)
        .options(defer(Import.content), defer(Import.extracted_content), defer(Import.summary_text))
    )
    if status is not None:
        query = query.where(Import.status == status)
    return paginate(db, query, page, Import.created_at, Import.id, lambda i: import_out(i, with_content=False))


@router.get("/imports/{import_id}")
def get_import(import_id: uuid.UUID, user: CurrentUser, db: Db) -> ImportResponse:
    return ImportResponse(item=import_out(get_owned(db, user, import_id)))


@router.put("/imports/{import_id}/content")
def save_import_content(import_id: uuid.UUID, body: ContentBody, user: CurrentUser, db: Db) -> RevResponse:
    item = get_owned(db, user, import_id, lock=True)
    if item.status != "needs_review":
        raise wrong_state("This upload is not waiting to be checked.")
    data = body.content.to_json()
    if data != item.content:
        if body.rev != item.rev:
            raise stale_rev(import_out(item).model_dump(mode="json"))
        item.content, item.rev = data, item.rev + 1
    db.commit()
    return RevResponse(rev=item.rev)


@router.post("/imports/{import_id}/confirm", status_code=201)
def confirm_import(import_id: uuid.UUID, body: ConfirmBody, user: CurrentUser, db: Db) -> ResumeResponse:
    item = get_owned(db, user, import_id, lock=True)
    if item.status != "needs_review":
        raise wrong_state("This upload is not waiting to be checked.")
    can_keep = item.source_map is not None
    template_id = resumes.check_design(db, user.id, body.render_mode, body.template_id, can_keep)
    resume = resumes.create(
        db,
        user.id,
        body.title,
        ResumeContent.model_validate(item.content),
        render_mode=body.render_mode,
        template_id=template_id,
        origin="import",
        source=resumes.Source(
            file_id=(item.docx_file_id or item.file_id) if can_keep else None,
            content=item.extracted_content if can_keep else None,
            map=item.source_map,
            reason=item.keep_look_reason,
        ),
    )
    if body.render_mode == "original_file" and item.source_pages:
        db.query(ResumeVersion).filter_by(resume_id=resume.id).update({"page_count": item.source_pages})
    item.status, item.resume_id = "confirmed", resume.id
    return answer(db, resume)


@router.delete("/imports/{import_id}", status_code=204)
def delete_import(import_id: uuid.UUID, user: CurrentUser, db: Db) -> None:
    db.delete(get_owned(db, user, import_id))
    db.commit()
