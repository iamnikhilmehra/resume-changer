"""Refusing Word files that would make a program fetch something by itself.

Links that people click are fine. Pictures, templates and fields that load from elsewhere are not: converting
such a file would let a stranger reach our network or read our files.
"""

import posixpath
import re
import zipfile
from typing import Any

from lxml import etree

from app.errors import ApiError

CLICKABLE = {"hyperlink", "hlinkClick", "hlinkHover", "hlinkMouseOver"}
_FETCHES = re.compile(
    r"(?<![\w/.:-])(INCLUDEPICTURE|INCLUDETEXT|INCLUDE|LINK|DDEAUTO|DDE|IMPORT)(?![\w/.:-])", re.IGNORECASE
)
_ADDRESS = re.compile(r"\s*(?:[a-z][a-z0-9+.-]*:|\\\\|//)", re.IGNORECASE)


def unsupported(message: str) -> ApiError:
    return ApiError(415, "unsupported_file", message)


def _refuse() -> ApiError:
    return unsupported("This file loads content from another place. Save it as a PDF and upload that instead.")


def _parse(data: bytes) -> Any:
    return etree.fromstring(data, etree.XMLParser(resolve_entities=False, no_network=True))


def _name(tag: Any) -> tuple[str, str]:
    """(namespace, local name)"""
    if not isinstance(tag, str):
        return "", ""
    namespace, _, local = tag.rpartition("}")
    return namespace.lstrip("{"), local


def check_outside_content(archive: zipfile.ZipFile) -> None:
    names = {e.filename: e for e in archive.infolist()}
    for name, entry in names.items():
        if name.lower().endswith(".rels"):
            for relation in _parse(archive.read(entry)):
                outside = relation.get("TargetMode") == "External"
                if outside and not relation.get("Type", "").endswith("/hyperlink"):
                    raise _refuse()
    for name, entry in names.items():
        if name.lower().startswith("word/") and name.lower().endswith(".xml"):
            rels = names.get(posixpath.join(posixpath.dirname(name), "_rels", posixpath.basename(name) + ".rels"))
            outside = set()
            if rels is not None:
                outside = {r.get("Id") for r in _parse(archive.read(rels)) if r.get("TargetMode") == "External"}
            _check_part(_parse(archive.read(entry)), outside)


def _check_part(root: Any, outside: set[str | None]) -> None:
    fields: list[str] = []  # the instructions of the fields we are inside of
    for element in root.iter():
        namespace, local = _name(element.tag)
        for attribute, value in element.attrib.items():
            space, plain = _name(attribute)
            # A link's id used by anything other than a link, such as a picture.
            if space.endswith("/relationships") and value in outside and local not in CLICKABLE:
                raise _refuse()
            # Old drawings can hold an address directly.
            old_drawing = namespace.startswith("urn:schemas-microsoft-com:")
            if old_drawing and (plain == "src" or space.endswith(":office:office")) and _ADDRESS.match(value):
                raise _refuse()
            if local == "fldSimple" and plain == "instr":
                _check_field(value)
        if local == "fldChar":
            kind = next((v for a, v in element.attrib.items() if _name(a)[1] == "fldCharType"), "")
            if kind == "begin":
                fields.append("")
            elif kind in ("separate", "end") and fields:
                _check_field(fields[-1])
                if kind == "end":
                    fields.pop()
        elif local == "instrText":
            if fields:
                fields[-1] += element.text or ""
            else:
                _check_field(element.text or "")
    for unfinished in fields:
        _check_field(unfinished)


def _check_field(instruction: str) -> None:
    if _FETCHES.search(re.sub(r'"[^"]*"', " ", instruction)):
        raise _refuse()
