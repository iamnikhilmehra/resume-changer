"""What each kind of background task does."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select

from app import making, resumes
from app.documents.pdf import first_page_image
from app.models import File, Render, Resume, ResumeVersion
from app.storage import file_url, save_file
from app.tasks.import_task import import_failed, run_import
from app.tasks.tailoring_task import run_tailoring, tailoring_failed
from app.tasks.worker import Handler, OnFailed, Run, TaskFailed


def _resume(run: Run, *, lock: bool = False) -> Resume:
    query = select(Resume).where(
        Resume.id == uuid.UUID(run.payload["resume_id"]), Resume.user_id == run.claim.user_id
    )
    resume = run.db.scalar(query.with_for_update(key_share=True) if lock else query)
    if resume is None:
        raise TaskFailed("not_found", "This resume was deleted.")
    return resume


def _make(run: Run, design: making.Design, format: str) -> Render:
    try:
        return making.make(run.db, run.ctx, design, format)
    except making.CannotMake as problem:
        raise TaskFailed(problem.code, problem.message) from problem


def preview_result(rev: int, made: Render, before: int | None) -> dict[str, Any]:
    return {
        "kind": "preview",
        "preview": {
            "rev": rev,
            "pdf_url": file_url(made.file_id),
            "page_count": made.page_count,
            "warnings": _warnings(made, before),
        },
    }


def _warnings(made: Render, before: int | None) -> list[dict[str, str]]:
    if making.has_replaced_design(made):
        return made.warnings  # its pages belong to another design
    return made.warnings + making.page_count_warning(before, made.page_count)


def latest_page_count(run_db, resume: Resume) -> int | None:
    return run_db.scalar(
        select(ResumeVersion.page_count).where(
            ResumeVersion.resume_id == resume.id, ResumeVersion.number == resume.latest_version
        )
    )


def make_preview(run: Run) -> dict[str, Any]:
    resume, rev = _resume(run), run.payload["rev"]
    if resume.working_rev != rev:
        raise TaskFailed("superseded", "A newer preview has replaced this one.")
    made = _make(run, resumes.working_design(resume), "pdf")
    file = run.db.get_one(File, made.file_id)
    picture = first_page_image(run.ctx.storage.get(file.storage_key))
    resume = _resume(run, lock=True)
    thumbnail = save_file(run.db, run.ctx.storage, resume.user_id, picture, "thumbnail.png", "image/png")
    resume.thumbnail_file_id = thumbnail.id
    return preview_result(rev, made, latest_page_count(run.db, resume))


def export_result(resume: Resume, number: int, format: str, made: Render, before: int | None) -> dict[str, Any]:
    expires = datetime.now(UTC) + timedelta(hours=24)
    return {
        "kind": "export",
        "file": {
            "url": file_url(made.file_id),
            "filename": making.download_name(resume.title, number, format),
            "format": format,
            "page_count": made.page_count,
            "warnings": _warnings(made, before),
            "expires_at": expires.isoformat().replace("+00:00", "Z"),
        },
    }


def make_export(run: Run) -> dict[str, Any]:
    resume, number, format = _resume(run), run.payload["number"], run.payload["format"]
    version = run.db.scalar(
        select(ResumeVersion).where(ResumeVersion.resume_id == resume.id, ResumeVersion.number == number)
    )
    if version is None:
        raise TaskFailed("not_found", "This version was deleted.")
    made = _make(run, resumes.version_design(resume, version), format)
    if made.page_count and version.page_count is None and not making.has_replaced_design(made):
        version.page_count = made.page_count
    file = run.db.get_one(File, made.file_id)
    file.filename = making.download_name(resume.title, number, format)
    return export_result(resume, number, format, made, resumes.page_count_before(run.db, resume, number))


HANDLERS: dict[str, tuple[Handler, OnFailed | None]] = {
    "preview": (make_preview, None),
    "export": (make_export, None),
    "import": (run_import, import_failed),
    "tailoring": (run_tailoring, tailoring_failed),
}
