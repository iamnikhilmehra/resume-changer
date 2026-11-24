"""Turning resume content into finished files, once per distinct content and design."""

import hashlib
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.content.models import ResumeContent, fingerprint
from app.context import AppContext
from app.documents.docx_export import export_docx
from app.documents.docx_writer import apply_changes
from app.documents.pdf import read_pdf
from app.latex.render import render_resume
from app.models import File, Render
from app.storage import save_file
from app.templates import BUILTIN, BY_ID, BuiltinTemplate

# Change this when the way files are made changes, so older ones are not reused.
RECIPE = "1"
STAND_IN = min(BUILTIN.values(), key=lambda template: template.position)
MEDIA_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "png": "image/png",
}


@dataclass(frozen=True)
class Design:
    """One state of a resume: what it says and how it looks."""

    user_id: uuid.UUID
    content: dict[str, Any]
    render_mode: str
    template_id: uuid.UUID | None
    source_file_id: uuid.UUID | None = None
    source_content: dict[str, Any] | None = None
    source_map: dict[str, Any] | None = None

    def key(self, format: str, *, replaced: bool) -> str:
        parts = [RECIPE, format, fingerprint(self.content, self.render_mode, self.template_id)]
        if self.render_mode == "template" and self.template_id in BY_ID:
            parts.append(BY_ID[self.template_id].source())
        if self.render_mode == "original_file":
            parts.append(str(self.source_file_id))
        if replaced:
            parts.append(STAND_IN.source())
        return hashlib.sha256("\n".join(parts).encode()).hexdigest()


class CannotMake(Exception):
    """This file cannot be made here. The message is safe to show to the user."""

    def __init__(self, code: str, message: str):
        super().__init__(code)
        self.code, self.message = code, message


@dataclass(frozen=True)
class Made:
    data: bytes
    page_count: int | None
    warnings: list[dict[str, str]]


def available_formats(ctx: AppContext, render_mode: str) -> list[str]:
    """Every resume offers PDF and Word. Only a server that can make no PDF at all offers just Word."""
    if render_mode == "template":
        return ["pdf", "docx"] if ctx.compiler else ["docx"]
    return ["docx", "pdf"] if ctx.converter or ctx.compiler else ["docx"]


def _replaces_design(ctx: AppContext, design: Design, format: str) -> bool:
    """Whether a template stands in, because nothing here can turn the user's own Word design into a PDF."""
    return design.render_mode == "original_file" and format == "pdf" and ctx.converter is None


def has_replaced_design(made: Render) -> bool:
    return any(w["code"] == "design_replaced" for w in made.warnings)


def _find(db: Session, design: Design, key: str) -> Render | None:
    return db.scalar(select(Render).where(Render.user_id == design.user_id, Render.key == key))


def find(db: Session, ctx: AppContext, design: Design, format: str) -> Render | None:
    """A file made earlier. Using it keeps it from being cleaned up for another while."""
    made = _find(db, design, design.key(format, replaced=_replaces_design(ctx, design, format)))
    if made:
        made.created_at = datetime.now(UTC)
    return made


def make(db: Session, ctx: AppContext, design: Design, format: str) -> Render:
    earlier = find(db, ctx, design, format)
    if earlier:
        return earlier
    replaced = _replaces_design(ctx, design, format)
    key = design.key(format, replaced=replaced)
    source = _source_file(db, ctx, design)
    db.commit()  # give the connection back while the file is being made
    if replaced:
        made = _with_stand_in(ctx, design)
    elif design.render_mode == "template":
        made = _from_template(ctx, design, BY_ID[design.template_id], format)
    else:
        made = _from_own_file(ctx, design, format, source)
    file = save_file(db, ctx.storage, design.user_id, made.data, f"resume.{format}", MEDIA_TYPES[format])
    db.execute(
        insert(Render)
        .values(
            user_id=design.user_id,
            key=key,
            file_id=file.id,
            page_count=made.page_count,
            warnings=made.warnings,
        )
        .on_conflict_do_nothing()
    )
    return db.scalars(select(Render).where(Render.user_id == design.user_id, Render.key == key)).one()


def _source_file(db: Session, ctx: AppContext, design: Design) -> bytes:
    if design.render_mode == "template":
        return b""
    return ctx.storage.get(db.get_one(File, design.source_file_id).storage_key)


def _from_template(ctx: AppContext, design: Design, template: BuiltinTemplate, format: str) -> Made:
    content = ResumeContent.model_validate(design.content)
    if format == "docx":
        return Made(export_docx(content), None, [])
    if ctx.compiler is None:
        raise CannotMake("pdf_unavailable", "PDFs cannot be made on this server.")
    rendered = render_resume(content, template, ctx.compiler)
    return Made(rendered.pdf, rendered.page_count, rendered.warnings)


def _with_stand_in(ctx: AppContext, design: Design) -> Made:
    made = _from_template(ctx, design, STAND_IN, "pdf")
    message = (
        f"This PDF uses the {STAND_IN.name} template, because your own Word design cannot be turned into a PDF "
        "here. The Word download has your design."
    )
    return Made(made.data, made.page_count, [{"code": "design_replaced", "message": message}, *made.warnings])


def _from_own_file(ctx: AppContext, design: Design, format: str, source: bytes) -> Made:
    before = ResumeContent.model_validate(design.source_content)
    after = ResumeContent.model_validate(design.content)
    changed, problems = apply_changes(source, before, design.source_map, after)
    warnings = []
    if problems:
        message = "These changes could not be placed in your Word file: " + "; ".join(problems) + "."
        warnings.append({"code": "change_not_placed", "message": message})
    if format == "docx":
        return Made(changed, None, warnings)
    pdf = ctx.converter.convert(changed, "docx", "pdf")
    return Made(pdf, read_pdf(pdf, max_pages=1).page_count, warnings)


def page_count_warning(before: int | None, after: int | None) -> list[dict[str, str]]:
    if before and after and after > before:
        message = f"The resume is now {after} pages. It was {before}."
        return [{"code": "page_count_increased", "message": message}]
    return []


def download_name(title: str, number: int, format: str) -> str:
    safe = re.sub(r"[^\w\s.()&+-]", " ", title)
    safe = re.sub(r"\s+", " ", safe).strip(" .")[:80] or "Resume"
    return f"{safe} v{number}.{format}"
