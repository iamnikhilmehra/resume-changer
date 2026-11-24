"""Reading an upload or a written summary into fields."""

import logging
import uuid
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import importing
from app.ai.base import AIRefused, AIUnavailable, ResumeSource
from app.context import AppContext
from app.documents.convert import ConvertError
from app.documents.docx_reader import DocxParagraph, read_docx
from app.documents.docx_text import UnreadableDocx
from app.documents.latex_reader import UnreadableLatex, read_tex, read_zip
from app.documents.pdf import UnreadablePdf, read_pdf
from app.documents.upload import check_upload
from app.errors import ApiError
from app.making import MEDIA_TYPES
from app.models import File, Import
from app.storage import save_file
from app.tasks.queue import Claim
from app.tasks.worker import Run, TaskFailed, TryAgain

log = logging.getLogger(__name__)
NOT_EDITABLE = "A PDF cannot be edited directly, so it needs a template."
NOT_YET = "Keeping the design of a LaTeX file is not available yet, so it needs a template."


def unreadable(message: str) -> TaskFailed:
    return TaskFailed("file_unreadable", message)


class asking_ai:
    """Turns AI problems into what the user should see."""

    def __enter__(self) -> None:
        return None

    def __exit__(self, kind, error, trace) -> None:
        if isinstance(error, AIUnavailable):
            raise TryAgain("ai_unavailable", "The AI service is busy. Please try again later.") from error
        if isinstance(error, AIRefused):
            raise TaskFailed("ai_unavailable", "The AI could not work with this text.") from error


def _get(run: Run, *, lock: bool = False) -> Import:
    query = select(Import).where(
        Import.id == uuid.UUID(run.payload["import_id"]), Import.user_id == run.claim.user_id
    )
    item = run.db.scalar(query.with_for_update(key_share=True) if lock else query)
    if item is None:
        raise TaskFailed("not_found", "This upload was deleted.")
    return item


def run_import(run: Run) -> dict[str, Any]:
    item = _get(run)
    values = _read_summary(run, item) if item.source_kind == "summary" else _read_file(run, item)
    item = _get(run, lock=True)
    for name, value in values.items():
        setattr(item, name, value)
    item.status = "needs_review"
    return {"kind": "import", "import_id": str(item.id)}


def _read_summary(run: Run, item: Import) -> dict[str, Any]:
    run.step("extracting_fields")
    summary = item.summary_text
    run.release()
    with asking_ai():
        read = run.ctx.ai.read_summary(summary).value
    run.step("checking_fields")
    content = importing.build_content(read)
    data = content.to_json()
    return {
        "content": data,
        "extracted_content": data,
        "flags": importing.find_summary_flags(content, read, summary),
    }


def _read_file(run: Run, item: Import) -> dict[str, Any]:
    run.step("reading_file")
    kind, file = item.source_kind, run.db.get_one(File, item.file_id)
    file_id, data = file.id, run.ctx.storage.get(file.storage_key)
    run.release()
    values: dict[str, Any] = {}
    paragraphs: list[DocxParagraph] = []
    if kind == "pdf":
        try:
            text = read_pdf(data).text
        except UnreadablePdf as error:
            raise unreadable("We could not open this PDF.") from error
        source = ResumeSource(text=text, pdf=data)
        values |= {"preview_file_id": file_id, "keep_look_reason": NOT_EDITABLE}
    elif kind in ("tex", "zip"):
        try:
            latex = read_tex(data) if kind == "tex" else read_zip(data)
        except UnreadableLatex as error:
            raise unreadable("We could not read this LaTeX.") from error
        text, source = latex.plain, ResumeSource(text=latex.source)
        if not text.strip():
            raise unreadable("We could not find any text in this file.")
        values["keep_look_reason"] = NOT_YET
    else:
        if kind == "doc":
            data = _doc_to_docx(run.ctx, data)
            values["docx_file_id"] = _save(run, data, "resume.docx", "docx")
        try:
            paragraphs = read_docx(data)
        except UnreadableDocx as error:
            raise unreadable("We could not open this Word file.") from error
        if not paragraphs:
            raise unreadable("We could not find any text in this file.")
        text = "\n".join(p.text for p in paragraphs)
        marked = "\n".join(f"• {p.marked}" if p.is_bullet else p.marked for p in paragraphs)
        source = ResumeSource(text=marked)
        values |= _preview(run, data)
    run.release()

    run.step("extracting_fields")
    with asking_ai():
        read = run.ctx.ai.read_resume(source).value

    run.step("checking_fields")
    content = importing.build_content(read)
    data_out = content.to_json()
    values |= {
        "content": data_out,
        "extracted_content": data_out,
        "flags": importing.find_flags(content, read, text),
    }
    if paragraphs:
        places = importing.map_to_paragraphs(content, paragraphs)
        problem = importing.keep_look_problem(content, places)
        values |= {"source_map": None if problem else places, "keep_look_reason": problem}
    return values


def _doc_to_docx(ctx: AppContext, data: bytes) -> bytes:
    if ctx.converter is None:
        raise unreadable("Old .doc files cannot be read here. Save it as .docx or PDF and try again.")
    try:
        made = ctx.converter.convert(data, "doc", "docx")
    except ConvertError as error:
        raise unreadable("We could not open this Word file.") from error
    try:
        check_upload("resume.docx", made)  # an old file can hide the same things as a new one
    except ApiError as error:
        raise TaskFailed(error.code, error.message) from error
    return made


def _preview(run: Run, data: bytes) -> dict[str, Any]:
    """A PDF of the original. The upload is still useful without one."""
    if run.ctx.converter is None:
        return {}
    try:
        pdf = run.ctx.converter.convert(data, "docx", "pdf")
        pages = read_pdf(pdf, max_pages=1).page_count
    except (ConvertError, UnreadablePdf):
        log.warning("No preview for import %s", run.payload["import_id"])
        return {}
    return {"preview_file_id": _save(run, pdf, "original.pdf", "pdf"), "source_pages": pages}


def _save(run: Run, data: bytes, name: str, format: str) -> uuid.UUID:
    file = save_file(run.db, run.ctx.storage, run.claim.user_id, data, name, MEDIA_TYPES[format])
    return file.id


def import_failed(db: Session, _: AppContext, claimed: Claim, error: dict[str, Any]) -> None:
    db.execute(
        update(Import)
        .where(Import.id == uuid.UUID(claimed.payload["import_id"]))
        .values(status="failed", error=error)
    )
