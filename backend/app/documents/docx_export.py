"""A clean, simple Word file made from resume fields."""

import io
import re
from typing import Any

from docx import Document
from docx.document import Document as WordDocument
from docx.enum.text import WD_TAB_ALIGNMENT
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor
from docx.text.paragraph import Paragraph

from app.content import inline
from app.content.models import Entry, ResumeContent, Section
from app.latex.render import format_dates

PAGE_WIDTH, MARGIN = Mm(210), Mm(18)


def _prepare(document: WordDocument) -> None:
    page = document.sections[0]
    page.page_width, page.page_height = PAGE_WIDTH, Mm(297)
    page.left_margin = page.right_margin = MARGIN
    page.top_margin = page.bottom_margin = Mm(15)
    normal = document.styles["Normal"]
    normal.font.name, normal.font.size = "Calibri", Pt(10.5)
    normal.paragraph_format.space_after = Pt(0)
    heading = document.styles["Heading 1"]
    heading.font.name, heading.font.size, heading.font.bold = "Calibri", Pt(12.5), True
    heading.font.color.rgb = RGBColor(0, 0, 0)
    heading.paragraph_format.space_before, heading.paragraph_format.space_after = Pt(10), Pt(3)
    document.styles["List Bullet"].paragraph_format.space_after = Pt(1)


def _add_link(document: WordDocument, paragraph: Paragraph, label: str, url: str) -> Any:
    relation = document.part.relate_to(url, RELATIONSHIP_TYPE.HYPERLINK, is_external=True)
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), relation)
    run = paragraph.add_run(label)
    link.append(run._r)
    paragraph._p.append(link)
    return run


def _add_marked(document: WordDocument, paragraph: Paragraph, text: str) -> None:
    for span in inline.parse(text.strip()):
        is_link = span.href is not None
        run = _add_link(document, paragraph, span.text, span.href) if is_link else paragraph.add_run(span.text)
        run.bold, run.italic = span.bold or None, span.italic or None


def _header(document: WordDocument, content: ResumeContent) -> None:
    basics = content.basics
    if basics.full_name:
        run = document.add_paragraph().add_run(basics.full_name)
        run.bold, run.font.size = True, Pt(20)
    if basics.headline:
        document.add_paragraph().add_run(basics.headline).font.size = Pt(12)
    contacts = [c for c in (basics.email, basics.phone, basics.location) if c and c.strip()]
    if contacts or basics.links:
        line = document.add_paragraph()
        line.add_run(" | ".join(contacts))
        for index, link in enumerate(basics.links):
            if contacts or index:
                line.add_run(" | ")
            _add_link(document, line, link.label or link.url, link.url)


def _entry(document: WordDocument, entry: Entry) -> None:
    heading, dates = entry.title or entry.organization, format_dates(entry)
    if heading or dates:
        line = document.add_paragraph()
        line.paragraph_format.space_before = Pt(4)
        line.paragraph_format.keep_with_next = True
        line.paragraph_format.tab_stops.add_tab_stop(PAGE_WIDTH - 2 * MARGIN, WD_TAB_ALIGNMENT.RIGHT)
        line.add_run(heading or "").bold = True
        if dates:
            line.add_run(f"\t{dates}")
    under = [entry.organization if entry.title else None, entry.location]
    if any(under):
        document.add_paragraph().add_run(", ".join(p for p in under if p)).italic = True
    if entry.note and entry.note.strip():
        _add_marked(document, document.add_paragraph(), entry.note)
    if entry.url:
        label = re.sub(r"^(https?://|mailto:)(www\.)?", "", entry.url).rstrip("/")
        _add_link(document, document.add_paragraph(), label, entry.url)
    for bullet in entry.bullets:
        if not bullet.hidden and bullet.text.strip():
            _add_marked(document, document.add_paragraph(style="List Bullet"), bullet.text)


def _has_content(entry: Entry) -> bool:
    fields = (entry.title, entry.organization, entry.location, entry.note, entry.url)
    return any(fields) or any(not b.hidden and b.text.strip() for b in entry.bullets)


def _section(document: WordDocument, section: Section) -> None:
    if section.type == "summary":
        lines = [line for line in section.text.split("\n") if line.strip()]
        if lines:
            document.add_heading(section.title, 1)
            for line in lines:
                _add_marked(document, document.add_paragraph(), line)
    elif section.type in ("skills", "languages"):
        groups = [g for g in section.groups if not g.hidden and any(s.strip() for s in g.skills)]
        if groups:
            document.add_heading(section.title, 1)
            for group in groups:
                line = document.add_paragraph()
                if group.name:
                    line.add_run(f"{group.name}: ").bold = True
                line.add_run(", ".join(s for s in group.skills if s.strip()))
    else:
        entries = [e for e in section.entries if not e.hidden and _has_content(e)]
        if entries:
            document.add_heading(section.title, 1)
            for entry in entries:
                _entry(document, entry)


def export_docx(content: ResumeContent) -> bytes:
    document = Document()
    _prepare(document)
    _header(document, content)
    for section in content.sections:
        if not section.hidden:
            _section(document, section)
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()
