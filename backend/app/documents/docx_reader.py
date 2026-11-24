"""Reading the text of a Word file."""

import re
from dataclasses import dataclass
from typing import Any

from docx.oxml.ns import qn

from app.content import inline
from app.content.inline import Span
from app.documents.docx_text import is_on, open_docx, paragraphs, pieces

BULLET_GLYPH = re.compile(r"^\s*[•·●▪■◦○‣∙⁃➢➤►✓✔–—*-]\s+")


@dataclass(frozen=True)
class DocxParagraph:
    place: str
    text: str  # plain, without a typed bullet character
    marked: str  # the same with inline marks
    is_bullet: bool
    is_heading: bool


def _link_target(link: Any, part: Any) -> str | None:
    relation = part.rels.get(link.get(qn("r:id"))) if link is not None else None
    return relation.target_ref if relation is not None and relation.is_external else None


def _spans(element: Any, part: Any) -> list[Span]:
    spans = [
        Span(p.text, is_on(p.run, "w:b"), is_on(p.run, "w:i"), _link_target(p.link, part)) for p in pieces(element)
    ]
    visible = [s for s in spans if s.text.strip()]
    # Formatting that covers the whole line is part of its design, so it is not a mark.
    whole_bold = bool(visible) and all(s.bold for s in visible)
    whole_italic = bool(visible) and all(s.italic for s in visible)
    return inline.merge(
        [Span(s.text, s.bold and not whole_bold, s.italic and not whole_italic, s.href) for s in spans]
    )


def _without_bullet(spans: list[Span]) -> list[Span]:
    text = "".join(s.text for s in spans)
    cut = len(text) - len(BULLET_GLYPH.sub("", text))
    kept = []
    for span in spans:
        kept.append(Span(span.text[cut:], span.bold, span.italic, span.href))
        cut = max(0, cut - len(span.text))
    return kept


def _trim(spans: list[Span]) -> list[Span]:
    spans = [Span(re.sub(r"[ \n\r]+", " ", s.text), s.bold, s.italic, s.href) for s in spans if s.text]
    if spans:
        first, last = spans[0], spans[-1]
        spans[0] = Span(first.text.lstrip(), first.bold, first.italic, first.href)
        last = spans[-1]
        spans[-1] = Span(last.text.rstrip(), last.bold, last.italic, last.href)
    return inline.merge(spans)


def _is_list(element: Any) -> bool:
    properties = element.find(qn("w:pPr"))
    if properties is None:
        return False
    if properties.find(qn("w:numPr")) is not None:
        return True
    style = properties.find(qn("w:pStyle"))
    return style is not None and style.get(qn("w:val"), "").lower().startswith("list")


def _is_heading(element: Any) -> bool:
    style = element.find(f"{qn('w:pPr')}/{qn('w:pStyle')}")
    return style is not None and style.get(qn("w:val"), "").lower().startswith(("heading", "title"))


def read_docx(data: bytes) -> list[DocxParagraph]:
    """Every paragraph with text: headers first, then the body in order, then footers."""
    found = []
    for place, element, part in paragraphs(open_docx(data)):
        spans = _spans(element, part)
        text = "".join(s.text for s in spans)
        if not text.strip():
            continue
        has_glyph = BULLET_GLYPH.match(text) is not None
        spans = _trim(_without_bullet(spans) if has_glyph else spans)
        found.append(
            DocxParagraph(
                place=place,
                text="".join(s.text for s in spans),
                marked=inline.write(spans),
                is_bullet=has_glyph or _is_list(element),
                is_heading=_is_heading(element),
            )
        )
    return found
