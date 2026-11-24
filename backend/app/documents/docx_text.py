"""Finding the paragraphs and text of a Word file, including tables, headers and text boxes."""

import io
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from docx import Document
from docx.document import Document as WordDocument
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.opc.exceptions import PackageNotFoundError
from docx.oxml.ns import qn
from lxml import etree

FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
# Wrappers whose text belongs to the paragraph around them. Anything else (drawings, deletions) does not.
WRAPPERS = {
    qn("w:hyperlink"),
    qn("w:ins"),
    qn("w:smartTag"),
    qn("w:sdt"),
    qn("w:sdtContent"),
    qn("w:fldSimple"),
}
TEXT_OF = {qn("w:tab"): "\t", qn("w:br"): "\n", qn("w:cr"): "\n", qn("w:noBreakHyphen"): "-"}


class UnreadableDocx(Exception):
    pass


@dataclass(frozen=True)
class TextPiece:
    """A bit of text and the XML it came from."""

    text: str
    run: Any
    child: Any
    link: Any | None  # the w:hyperlink it is inside, if any


def open_docx(data: bytes) -> WordDocument:
    try:
        return Document(io.BytesIO(data))
    except (PackageNotFoundError, KeyError, ValueError, zipfile.BadZipFile, etree.XMLSyntaxError) as error:
        raise UnreadableDocx(str(error)) from error


def _parts(document: WordDocument) -> Iterator[Any]:
    related = [r for r in document.part.rels.values() if not r.is_external]
    for kind in (RELATIONSHIP_TYPE.HEADER, None, RELATIONSHIP_TYPE.FOOTER):
        if kind is None:
            yield document.part
        else:
            yield from sorted((r.target_part for r in related if r.reltype == kind), key=lambda p: str(p.partname))


def paragraphs(document: WordDocument) -> Iterator[tuple[str, Any, Any]]:
    """(place, paragraph element, part). The place stays the same each time the same file is read."""
    for part in _parts(document):
        for index, element in enumerate(part.element.iter(qn("w:p"))):
            if next(element.iterancestors(FALLBACK), None) is None:
                yield f"{part.partname}:{index}", element, part


def pieces(paragraph: Any) -> Iterator[TextPiece]:
    def walk(node: Any, link: Any | None) -> Iterator[TextPiece]:
        for child in node:
            if child.tag == qn("w:r"):
                for item in child:
                    if item.tag == qn("w:t"):
                        yield TextPiece(item.text or "", child, item, link)
                    elif item.tag in TEXT_OF:
                        yield TextPiece(TEXT_OF[item.tag], child, item, link)
            elif child.tag in WRAPPERS:
                yield from walk(child, child if child.tag == qn("w:hyperlink") else link)

    yield from walk(paragraph, None)


def is_on(run: Any, tag: str) -> bool:
    """Whether a run switches on w:b or w:i itself."""
    properties = run.find(qn("w:rPr"))
    setting = properties.find(qn(tag)) if properties is not None else None
    return setting is not None and setting.get(qn("w:val"), "true") not in ("0", "false", "off")
