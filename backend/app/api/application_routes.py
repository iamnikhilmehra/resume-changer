import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from pydantic import AfterValidator, Field
from sqlalchemy import exists, select
from sqlalchemy.orm import Session, selectinload

from app.api.common import Body, CurrentUser, Db, Out, Page, Paging, paginate
from app.api.job_routes import find_job
from app.api.resume_routes import JOB_NAMES, JobRef
from app.content.models import many_lines
from app.errors import invalid, not_found
from app.models import Application, Resume, ResumeVersion, User

router = APIRouter(tags=["Applications"])

LIGHT = (
    selectinload(Application.job).load_only(*JOB_NAMES),
    selectinload(Application.resume).load_only(Resume.id, Resume.title),
)
Status = Literal["saved", "applied", "interviewing", "offer", "rejected", "withdrawn"]
Notes = Annotated[str, Field(max_length=5000), AfterValidator(many_lines)]


class ResumeRef(Out):
    id: uuid.UUID
    title: str


class ApplicationOut(Out):
    id: uuid.UUID
    job: JobRef
    resume: ResumeRef | None
    version_number: int | None
    status: Status
    applied_on: date | None
    notes: str | None
    updated_at: datetime


class ApplicationResponse(Out):
    application: ApplicationOut


class NewApplication(Body):
    job_description_id: uuid.UUID
    resume_id: uuid.UUID | None = None
    version_number: Annotated[int, Field(ge=1)] | None = None
    status: Status
    applied_on: date | None = None
    notes: Notes | None = None


class ApplicationChanges(Body):
    status: Status = "saved"
    applied_on: date | None = None
    notes: Notes | None = None


def application_out(item: Application) -> ApplicationOut:
    return ApplicationOut(
        id=item.id,
        job=JobRef.model_validate(item.job),
        resume=ResumeRef.model_validate(item.resume) if item.resume else None,
        version_number=item.version_number if item.resume else None,
        status=item.status,
        applied_on=item.applied_on,
        notes=item.notes,
        updated_at=item.updated_at,
    )


def get_owned(db: Session, user: User, application_id: uuid.UUID) -> Application:
    item = db.scalar(select(Application).where(Application.id == application_id, Application.user_id == user.id))
    if item is None:
        raise not_found("This application")
    return item


def answer(db: Session, item: Application) -> ApplicationResponse:
    db.commit()
    db.refresh(item)
    return ApplicationResponse(application=application_out(item))


@router.get("/applications")
def list_applications(
    user: CurrentUser, db: Db, page: Paging, status: Annotated[Status | None, Query()] = None
) -> Page[ApplicationOut]:
    query = select(Application).where(Application.user_id == user.id).options(*LIGHT)
    if status is not None:
        query = query.where(Application.status == status)
    return paginate(db, query, page, Application.updated_at, Application.id, application_out)


@router.post("/applications", status_code=201)
def create_application(body: NewApplication, user: CurrentUser, db: Db) -> ApplicationResponse:
    if find_job(db, user, body.job_description_id) is None:
        raise invalid("job_description_id", "Choose one of your job descriptions.")
    if body.resume_id is not None:
        owned = select(Resume.id).where(Resume.id == body.resume_id, Resume.user_id == user.id)
        if db.scalar(owned) is None:
            raise invalid("resume_id", "Choose one of your resumes.")
    if body.version_number is not None:
        there = exists().where(ResumeVersion.resume_id == body.resume_id, ResumeVersion.number == body.version_number)
        if body.resume_id is None or not db.scalar(select(there)):
            raise invalid("version_number", "Choose a saved version of this resume.")
    item = Application(user_id=user.id, **body.model_dump())
    db.add(item)
    return answer(db, item)


@router.patch("/applications/{application_id}")
def update_application(
    application_id: uuid.UUID, body: ApplicationChanges, user: CurrentUser, db: Db
) -> ApplicationResponse:
    item = get_owned(db, user, application_id)
    for name in body.model_fields_set:
        setattr(item, name, getattr(body, name))
    return answer(db, item)


@router.delete("/applications/{application_id}", status_code=204)
def delete_application(application_id: uuid.UUID, user: CurrentUser, db: Db) -> None:
    db.delete(get_owned(db, user, application_id))
    db.commit()
