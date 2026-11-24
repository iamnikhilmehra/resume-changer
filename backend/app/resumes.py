"""Resumes, their working copy, and saved versions."""

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.content.models import ResumeContent, blank, fingerprint
from app.errors import ApiError, invalid, not_found, stale_rev
from app.making import Design
from app.models import File, JobDescription, Resume, ResumeVersion, Template, User


def get_owned(db: Session, user: User, resume_id: uuid.UUID, *, lock: bool = False) -> Resume:
    query = select(Resume).where(Resume.id == resume_id, Resume.user_id == user.id)
    resume = db.scalar(query.with_for_update(key_share=True) if lock else query)
    if resume is None:
        raise not_found("This resume")
    return resume


def check_template(db: Session, user_id: uuid.UUID, template_id: uuid.UUID | None) -> uuid.UUID:
    template = db.get(Template, template_id) if template_id else None
    if template is None or template.owner_id not in (None, user_id):
        raise invalid("template_id", "Choose a template from the list.")
    return template.id


def can_keep_look(resume: Resume) -> bool:
    return resume.source_file_id is not None and resume.source_map is not None


def check_design(
    db: Session, user_id: uuid.UUID, render_mode: str, template_id: uuid.UUID | None, keep_look: bool
) -> uuid.UUID | None:
    if render_mode == "template":
        return check_template(db, user_id, template_id)
    if not keep_look:
        raise ApiError(
            422, "keep_look_unavailable", "We cannot edit the design of this file. Choose a template instead."
        )
    if template_id is not None:
        raise invalid("template_id", "Leave the template empty when keeping your own design.")
    return None


# --- creating


@dataclass(frozen=True)
class Source:
    """The Word file behind a resume that keeps its own design, and what it says."""

    file_id: uuid.UUID | None
    content: dict[str, Any] | None
    map: dict[str, Any] | None
    reason: str | None


def source_of(resume: Resume) -> Source:
    return Source(resume.source_file_id, resume.source_content, resume.source_map, resume.keep_look_reason)


def create(
    db: Session,
    user_id: uuid.UUID,
    title: str,
    content: ResumeContent,
    *,
    render_mode: str,
    template_id: uuid.UUID | None,
    origin: str,
    kind: str = "base",
    note: str | None = None,
    base: Resume | None = None,
    job: JobDescription | None = None,
    source: Source | None = None,
) -> Resume:
    """A new resume, with version 1 already saved."""
    data = content.to_json()
    resume = Resume(
        id=uuid.uuid4(),
        user_id=user_id,
        title=title,
        kind=kind,
        base_resume_id=base.id if base else None,
        job_description_id=job.id if job else None,
        working_content=data,
        working_render_mode=render_mode,
        working_template_id=template_id,
        working_rev=1,
        working_hash=fingerprint(data, render_mode, template_id),
        latest_version=0,
        archived=False,
    )
    if source is not None:
        resume.source_file_id, resume.source_content = source.file_id, source.content
        resume.source_map, resume.keep_look_reason = source.map, source.reason
    db.add(resume)
    db.flush()
    save_version(db, resume, origin, note)
    return resume


def create_blank(db: Session, user: User, title: str, template_id: uuid.UUID) -> Resume:
    template_id = check_template(db, user.id, template_id)
    return create(db, user.id, title, blank(), render_mode="template", template_id=template_id, origin="manual")


def duplicate(db: Session, resume: Resume, title: str) -> Resume:
    return create(
        db,
        resume.user_id,
        title,
        ResumeContent.model_validate(resume.working_content),
        render_mode=resume.working_render_mode,
        template_id=resume.working_template_id,
        origin="manual",
        kind=resume.kind,
        base=db.get(Resume, resume.base_resume_id) if resume.base_resume_id else None,
        job=db.get(JobDescription, resume.job_description_id) if resume.job_description_id else None,
        source=source_of(resume),
    )


# --- the working copy


def working_out(resume: Resume) -> dict[str, Any]:
    return {
        "content": resume.working_content,
        "render_mode": resume.working_render_mode,
        "template_id": str(resume.working_template_id) if resume.working_template_id else None,
        "keep_look": {"available": can_keep_look(resume), "reason": resume.keep_look_reason},
        "rev": resume.working_rev,
        "has_unsaved_changes": has_unsaved_changes(resume),
        "updated_at": resume.working_updated_at.isoformat().replace("+00:00", "Z"),
    }


def has_unsaved_changes(resume: Resume) -> bool:
    return resume.working_hash != resume.latest_hash


def save_working(
    db: Session,
    resume: Resume,
    rev: int,
    content: ResumeContent,
    render_mode: str,
    template_id: uuid.UUID | None,
) -> None:
    """The row must be locked. Saving exactly what is already there is not a conflict."""
    template_id = check_design(db, resume.user_id, render_mode, template_id, can_keep_look(resume))
    data = content.to_json()
    new_hash = fingerprint(data, render_mode, template_id)
    if new_hash == resume.working_hash:
        return
    if rev != resume.working_rev:
        raise stale_rev(working_out(resume))
    set_working(resume, data, render_mode, template_id)


def set_working(resume: Resume, data: dict[str, Any], render_mode: str, template_id: uuid.UUID | None) -> None:
    resume.working_content = data
    resume.working_render_mode = render_mode
    resume.working_template_id = template_id
    resume.working_hash = fingerprint(data, render_mode, template_id)
    resume.working_rev += 1
    resume.working_updated_at = func.now()


# --- versions


def save_version(db: Session, resume: Resume, origin: str, note: str | None = None) -> ResumeVersion:
    resume.latest_version += 1
    resume.latest_hash = resume.working_hash
    version = ResumeVersion(
        resume_id=resume.id,
        number=resume.latest_version,
        origin=origin,
        note=note,
        content=resume.working_content,
        content_hash=resume.working_hash,
        render_mode=resume.working_render_mode,
        template_id=resume.working_template_id,
    )
    db.add(version)
    db.flush()
    return version


def save_if_changed(db: Session, resume: Resume, note: str) -> None:
    if has_unsaved_changes(resume):
        save_version(db, resume, "manual", note)


def get_version(db: Session, resume: Resume, number: int) -> ResumeVersion:
    version = db.scalar(
        select(ResumeVersion).where(ResumeVersion.resume_id == resume.id, ResumeVersion.number == number)
    )
    if version is None:
        raise not_found("This version")
    return version


def restore(db: Session, resume: Resume, number: int) -> None:
    version = get_version(db, resume, number)
    save_if_changed(db, resume, f"Before restoring version {number}")
    set_working(resume, version.content, version.render_mode, version.template_id)
    save_version(db, resume, "restore", f"Restored from version {number}")


# --- files


def _design(resume: Resume, content: dict[str, Any], mode: str, template_id: uuid.UUID | None) -> Design:
    return Design(
        user_id=resume.user_id,
        content=content,
        render_mode=mode,
        template_id=template_id,
        source_file_id=resume.source_file_id,
        source_content=resume.source_content,
        source_map=resume.source_map,
    )


def working_design(resume: Resume) -> Design:
    return _design(resume, resume.working_content, resume.working_render_mode, resume.working_template_id)


def version_design(resume: Resume, version: ResumeVersion) -> Design:
    return _design(resume, version.content, version.render_mode, version.template_id)


def page_count_before(db: Session, resume: Resume, number: int) -> int | None:
    """How many pages the version before this one had, if it was ever made into a file."""
    if number > 1:
        return db.scalar(
            select(ResumeVersion.page_count).where(
                ResumeVersion.resume_id == resume.id, ResumeVersion.number == number - 1
            )
        )
    if resume.base_resume_id:
        return db.scalar(
            select(ResumeVersion.page_count)
            .where(ResumeVersion.resume_id == resume.base_resume_id, ResumeVersion.page_count.is_not(None))
            .order_by(ResumeVersion.number.desc())
            .limit(1)
        )
    return None


def owned_file(db: Session, user: User, file_id: uuid.UUID) -> File:
    file = db.scalar(select(File).where(File.id == file_id, File.user_id == user.id))
    if file is None:
        raise not_found("This file")
    return file
