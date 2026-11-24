"""Deciding whether an uploaded file is safe to open."""

import io
import zipfile
from pathlib import PurePath

import olefile
from lxml import etree

from app.documents.docx_text import UnreadableDocx, open_docx
from app.documents.latex_reader import MAX_TEX, has_document
from app.documents.pdf import UnreadablePdf, read_pdf
from app.errors import ApiError

ACCEPTED = ("docx", "doc", "pdf", "tex", "zip")
MAX_ENTRIES = 3000
MAX_UNPACKED = 100 * 1024 * 1024
MAX_PAGES = 15


def unsupported(message: str) -> ApiError:
    return ApiError(415, "unsupported_file", message)


def unreadable(message: str) -> ApiError:
    return ApiError(422, "file_unreadable", message)


def check_upload(filename: str, data: bytes) -> str:
    """The kind of file, or an ApiError. The contents must match the name."""
    kind = PurePath(filename).suffix.lower().lstrip(".")
    if kind not in ACCEPTED:
        raise unsupported("Please upload a Word (.docx, .doc), PDF or LaTeX (.tex, .zip) file.")
    if not data:
        raise unreadable("This file is empty.")
    checks = {"docx": _check_docx, "doc": _check_doc, "pdf": _check_pdf, "tex": _check_tex, "zip": _check_zip}
    checks[kind](data)
    return kind


def _check_pdf(data: bytes) -> None:
    if b"%PDF-" not in data[:1024]:
        raise unsupported("This is not a PDF file.")
    try:
        pages = read_pdf(data, max_pages=1).page_count
    except UnreadablePdf as error:
        raise unreadable("We could not open this PDF. It may be damaged or locked with a password.") from error
    if pages > MAX_PAGES:
        raise unreadable(f"This PDF has {pages} pages. A resume can have at most {MAX_PAGES}.")


def _check_doc(data: bytes) -> None:
    # Always as a stream: given short bytes, this library would open them as a file name.
    if not olefile.isOleFile(io.BytesIO(data)):
        raise unsupported("This is not a Word .doc file.")
    try:
        with olefile.OleFileIO(io.BytesIO(data)) as file:
            names = {"/".join(entry).lower() for entry in file.listdir()}
    except (OSError, ValueError, IndexError) as error:
        raise unreadable("We could not open this file. It may be damaged.") from error
    if any("vba" in name or name.startswith("macros") for name in names):
        raise unsupported("This file contains macros. Save it without them and try again.")
    if "worddocument" not in names:
        raise unsupported("This is not a Word .doc file.")


def _check_tex(data: bytes) -> None:
    if b"\0" in data:
        raise unsupported("This is not a LaTeX file.")
    if not data.strip():
        raise unreadable("This file is empty.")
    if len(data) > MAX_TEX:
        raise unreadable("This LaTeX file is too long.")


def _check_zip(data: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            _check_size(archive)
        if not has_document(data):
            raise unsupported("There is no LaTeX resume in this zip.")
    except (zipfile.BadZipFile, NotImplementedError, OSError, RuntimeError) as error:
        raise unreadable("We could not open this zip. It may be damaged or locked.") from error


def _check_size(archive: zipfile.ZipFile) -> None:
    entries = archive.infolist()
    if len(entries) > MAX_ENTRIES or sum(e.file_size for e in entries) > MAX_UNPACKED:
        raise unreadable("This file is too large once unpacked.")


def _check_docx(data: bytes) -> None:
    if not data.startswith(b"PK"):
        raise unsupported("This is not a Word .docx file. It may be locked with a password.")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            _check_size(archive)
            entries = archive.infolist()
            names = {e.filename.lower() for e in entries}
            if "word/document.xml" not in names:
                raise unsupported("This is not a Word .docx file.")
            if any(name.endswith("vbaproject.bin") for name in names):
                raise unsupported("This file contains macros. Save it without them and try again.")
            for entry in entries:
                if entry.filename.lower().endswith(".rels"):
                    _check_links(archive.read(entry))
    except (zipfile.BadZipFile, etree.XMLSyntaxError, NotImplementedError, OSError) as error:
        raise unreadable("We could not open this file. It may be damaged.") from error
    try:
        open_docx(data)
    except UnreadableDocx as error:
        raise unreadable("We could not open this file. It may be damaged.") from error


def _check_links(data: bytes) -> None:
    """Links people can click are fine. Anything Word would fetch by itself is not."""
    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    for relation in etree.fromstring(data, parser):
        outside = relation.get("TargetMode") == "External"
        if outside and not relation.get("Type", "").endswith("/hyperlink"):
            raise unsupported("This file loads content from another place. Save it as a PDF and upload that instead.")
