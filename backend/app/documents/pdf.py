"""Reading PDFs."""

import io
import threading
from dataclasses import dataclass

import pypdfium2 as pdfium

# PDFium is not safe to use from several threads at once.
_lock = threading.Lock()


class UnreadablePdf(Exception):
    """Damaged, or locked with a password."""


@dataclass(frozen=True)
class PdfText:
    text: str
    page_count: int


def _open(data: bytes) -> pdfium.PdfDocument:
    try:
        return pdfium.PdfDocument(data)
    except pdfium.PdfiumError as error:
        raise UnreadablePdf(str(error)) from error


def read_pdf(data: bytes, max_pages: int = 30) -> PdfText:
    with _lock:
        document = _open(data)
        try:
            pages = []
            for index in range(min(len(document), max_pages)):
                page = document[index]
                text = page.get_textpage()
                pages.append(text.get_text_range())
                text.close()
                page.close()
            return PdfText("\n".join(pages).replace("\r\n", "\n"), len(document))
        except pdfium.PdfiumError as error:
            raise UnreadablePdf(str(error)) from error
        finally:
            document.close()


def first_page_image(data: bytes, width: int = 600) -> bytes:
    """A PNG of the first page, for thumbnails."""
    with _lock:
        document = _open(data)
        try:
            page = document[0]
            image = page.render(scale=width / page.get_width()).to_pil()
            page.close()
        except (pdfium.PdfiumError, IndexError) as error:
            raise UnreadablePdf(str(error)) from error
        finally:
            document.close()
    out = io.BytesIO()
    image.convert("RGB").save(out, "PNG", optimize=True)
    return out.getvalue()
