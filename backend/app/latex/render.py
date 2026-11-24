"""Resume fields + a template = a PDF."""

import re
from dataclasses import dataclass, field
from typing import Any

import jinja2

from app.content import inline
from app.content.models import Entry, ResumeContent, Section
from app.documents.pdf import read_pdf
from app.latex.compile import Compiler
from app.latex.escape import Escaped, escape, escape_url
from app.templates import BuiltinTemplate

MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

# LaTeX is full of braces and percent signs, so the template marks look like LaTeX commands instead.
_jinja = jinja2.Environment(  # noqa: S701 - values are escaped for LaTeX before they get here
    block_start_string=r"\BLOCK{",
    block_end_string="}",
    variable_start_string=r"\VAR{",
    variable_end_string="}",
    comment_start_string=r"\NOTE{",
    comment_end_string="}",
    trim_blocks=True,
    lstrip_blocks=True,
    undefined=jinja2.StrictUndefined,
)


@dataclass
class Rendered:
    pdf: bytes
    page_count: int
    warnings: list[dict[str, str]]


def to_latex(text: str) -> Escaped:
    """Text with inline marks."""
    out, lost = "", frozenset[str]()
    for span in inline.parse(text):
        escaped = escape(span.text)
        piece, lost = escaped.latex, lost | escaped.replaced
        if span.italic:
            piece = rf"\textit{{{piece}}}"
        if span.bold:
            piece = rf"\textbf{{{piece}}}"
        if span.href:
            piece = rf"\weblink{{{escape_url(span.href)}}}{{{piece}}}"
        out += piece
    return Escaped(out, lost)


def format_date(value: str | None) -> str:
    if not value:
        return ""
    year, _, month = value.partition("-")
    return f"{MONTHS[int(month) - 1]} {year}" if month else year


def format_dates(entry: Entry) -> str:
    if entry.date_text:
        return entry.date_text
    end = "Present" if entry.is_current else format_date(entry.end_date)
    return " – ".join(part for part in (format_date(entry.start_date), end) if part)


@dataclass
class _Writer:
    """Escapes text and remembers what could not be printed, and the order things should appear in."""

    lost: set[str] = field(default_factory=set)
    order: list[str] = field(default_factory=list)

    def text(self, value: str | None, *, landmark: bool = False) -> str:
        return self._keep(escape(value.strip()), value, landmark) if value and value.strip() else ""

    def marked(self, value: str | None, *, landmark: bool = False) -> str:
        return self._keep(to_latex(value.strip()), value, landmark) if value and value.strip() else ""

    def _keep(self, escaped: Escaped, value: str, landmark: bool) -> str:
        self.lost |= escaped.replaced
        if landmark:
            self.order.append(inline.plain(value))
        return escaped.latex


def _entry(entry: Entry, write: _Writer) -> dict[str, Any] | None:
    title, organization = write.text(entry.title, landmark=True), write.text(entry.organization)
    location = write.text(entry.location)
    under = [organization, location] if title else [location]
    view = {
        "heading": title or organization,
        "subheading": ", ".join(part for part in under if part),
        "dates": write.text(format_dates(entry)),
        "url": escape_url(entry.url) if entry.url else "",
        "url_text": write.text(re.sub(r"^(https?://|mailto:)(www\.)?", "", entry.url).rstrip("/"))
        if entry.url
        else "",
        "note": write.marked(entry.note),
        "bullets": [b for b in (write.marked(b.text, landmark=True) for b in entry.bullets if not b.hidden) if b],
    }
    return view if any(view.values()) else None


def _section(section: Section, write: _Writer) -> dict[str, Any] | None:
    title = write.text(section.title, landmark=True)
    view: dict[str, Any] = {"title": title, "paragraphs": [], "entries": [], "groups": []}
    if section.type == "summary":
        lines = [line for line in section.text.split("\n") if line.strip()]
        view["paragraphs"] = [write.marked(line, landmark=True) for line in lines]
    elif section.type in ("skills", "languages"):
        for group in section.groups:
            skills = [s for s in group.skills if s.strip()]
            if not group.hidden and skills:
                view["groups"].append(
                    {"name": write.text(group.name), "skills": write.text(", ".join(skills), landmark=True)}
                )
    else:
        entries = (_entry(e, write) for e in section.entries if not e.hidden)
        view["entries"] = [e for e in entries if e]
    if view["paragraphs"] or view["entries"] or view["groups"]:
        return view
    write.order.remove(inline.plain(section.title)) if title else None
    return None


def _view(content: ResumeContent, write: _Writer) -> dict[str, Any]:
    basics = content.basics
    email = write.text(basics.email)
    contacts = [
        rf"\weblink{{mailto:{escape_url(basics.email.strip())}}}{{{email}}}" if email else "",
        write.text(basics.phone),
        write.text(basics.location),
    ]
    contacts += [rf"\weblink{{{escape_url(k.url)}}}{{{write.text(k.label or k.url)}}}" for k in basics.links]
    return {
        "name": write.text(basics.full_name, landmark=True),
        "headline": write.text(basics.headline),
        "contacts": [c for c in contacts if c],
        "sections": [v for v in (_section(s, write) for s in content.sections if not s.hidden) if v],
    }


def _squash(text: str) -> str:
    return re.sub(r"[\W_]+", "", text).lower()


def reads_in_order(pdf_text: str, landmarks: list[str]) -> bool:
    """Whether the text read back from the PDF keeps the order of the resume."""
    haystack, position = _squash(pdf_text), 0
    for landmark in landmarks:
        needle = _squash(landmark)[:40]
        if len(needle) < 4 or needle not in haystack:
            continue
        found = haystack.find(needle, position)
        if found == -1:
            return False
        position = found
    return True


def render_resume(content: ResumeContent, template: BuiltinTemplate, compiler: Compiler) -> Rendered:
    write = _Writer()
    latex = _jinja.from_string(template.source()).render(**_view(content, write))
    pdf = compiler.compile(latex)
    read = read_pdf(pdf)
    warnings = []
    if write.lost:
        shown = " ".join(sorted(write.lost)[:10])
        warnings.append({"code": "characters_replaced", "message": f"Some characters could not be printed: {shown}"})
    if not reads_in_order(read.text, write.order):
        warnings.append(
            {
                "code": "text_order_suspect",
                "message": "The text in the PDF may be read in the wrong order by an employer's system.",
            }
        )
    return Rendered(pdf, read.page_count, warnings)
