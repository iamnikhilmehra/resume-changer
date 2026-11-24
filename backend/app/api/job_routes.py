import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter
from pydantic import AfterValidator, Field
from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.api.common import Body, CurrentUser, Db, Out, Page, Paging, WebLink, paginate
from app.api.resume_routes import JobRef
from app.content.models import Short, many_lines
from app.errors import not_found, wrong_state
from app.models import Application, JobDescription, User

router = APIRouter(tags=["Job descriptions"])


class Requirement(Out):
    id: uuid.UUID
    text: str
    kind: Literal["must", "nice"]
    category: Literal["skill", "experience", "education", "other"]


class JobOut(JobRef):
    text: str
    source_url: str | None
    requirements: list[Requirement] | None
    created_at: datetime


class JobResponse(Out):
    job_description: JobOut


def _job_text(text: str) -> str:
    text = many_lines(text).strip()
    if not 200 <= len(text) <= 20_000:
        raise ValueError("Paste between 200 and 20,000 characters.")
    return text


class NewJob(Body):
    text: Annotated[str, Field(max_length=40_000), AfterValidator(_job_text)]
    company: Short | None = None
    role_title: Short | None = None
    source_url: WebLink | None = None


class JobChanges(Body):
    company: Short | None = None
    role_title: Short | None = None
    source_url: WebLink | None = None


def job_out(job: JobDescription) -> JobOut:
    return JobOut.model_validate(job)


def find_job(db: Session, user: User, job_id: uuid.UUID) -> JobDescription | None:
    return db.scalar(select(JobDescription).where(JobDescription.id == job_id, JobDescription.user_id == user.id))


def get_owned(db: Session, user: User, job_id: uuid.UUID) -> JobDescription:
    job = find_job(db, user, job_id)
    if job is None:
        raise not_found("This job description")
    return job


@router.get("/job-descriptions")
def list_job_descriptions(user: CurrentUser, db: Db, page: Paging) -> Page[JobOut]:
    query = select(JobDescription).where(JobDescription.user_id == user.id)
    return paginate(db, query, page, JobDescription.created_at, JobDescription.id, job_out)


@router.post("/job-descriptions", status_code=201)
def create_job_description(body: NewJob, user: CurrentUser, db: Db) -> JobResponse:
    job = JobDescription(user_id=user.id, **body.model_dump())
    db.add(job)
    db.commit()
    db.refresh(job)
    return JobResponse(job_description=job_out(job))


@router.get("/job-descriptions/{job_id}")
def get_job_description(job_id: uuid.UUID, user: CurrentUser, db: Db) -> JobResponse:
    return JobResponse(job_description=job_out(get_owned(db, user, job_id)))


@router.patch("/job-descriptions/{job_id}")
def update_job_description(job_id: uuid.UUID, body: JobChanges, user: CurrentUser, db: Db) -> JobResponse:
    job = get_owned(db, user, job_id)
    for name in body.model_fields_set:
        setattr(job, name, getattr(body, name))
    db.commit()
    return JobResponse(job_description=job_out(job))


@router.delete("/job-descriptions/{job_id}", status_code=204)
def delete_job_description(job_id: uuid.UUID, user: CurrentUser, db: Db) -> None:
    job = get_owned(db, user, job_id)
    if db.scalar(select(exists().where(Application.job_description_id == job.id))):
        raise wrong_state("An application uses this job description. Delete the application first.")
    db.delete(job)
    db.commit()
