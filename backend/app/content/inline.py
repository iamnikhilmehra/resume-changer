"""The three inline marks: **bold**, *italic* and [label](https://url).

A backslash before *, [, ] or \\ makes it a normal character.
"""

import re
from dataclasses import dataclass, replace

_LINK = re.compile(r"\[((?:\\.|[^\[\]\\])+)\]\(([^()\s]+)\)")
_ALLOWED_LINK = re.compile(r"(?:https?://|mailto:)[^\s<>\"\x00-\x1f\x7f-\x9f]+", re.IGNORECASE)
_ESCAPABLE = "\\*[]"


@dataclass(frozen=True)
class Span:
    text: str
    bold: bool = False
    italic: bool = False
    href: str | None = None


def is_allowed_link(url: str) -> bool:
    return _ALLOWED_LINK.fullmatch(url) is not None


def merge(spans: list[Span]) -> list[Span]:
    """Join neighbours that look the same."""
    merged: list[Span] = []
    for span in spans:
        if not span.text:
            continue
        if merged and replace(merged[-1], text="") == replace(span, text=""):
            merged[-1] = replace(span, text=merged[-1].text + span.text)
        else:
            merged.append(span)
    return merged


def _closing(text: str, start: int, mark: str) -> int:
    """Where `mark` closes, or -1. The marked text must not start or end with a space."""
    if start >= len(text) or text[start].isspace():
        return -1
    at = start
    while at < len(text):
        if text[at] == "\\":
            at += 2
            continue
        if text.startswith(mark, at) and at > start and not text[at - 1].isspace():
            stars = len(text[at:]) - len(text[at:].lstrip("*"))
            if mark == "**" and stars >= 2:
                return at + stars - 2 if stars == 3 else at
            if mark == "*" and stars != 2:
                return at
        if text[at] == "*":
            at += len(text[at:]) - len(text[at:].lstrip("*"))
        else:
            at += 1
    return -1


def parse(text: str, style: Span | None = None) -> list[Span]:
    style = style or Span("")
    spans: list[Span] = []
    plain_text = ""
    at = 0

    def flush() -> None:
        nonlocal plain_text
        spans.append(replace(style, text=plain_text))
        plain_text = ""

    while at < len(text):
        if text[at] == "\\" and at + 1 < len(text) and text[at + 1] in _ESCAPABLE:
            plain_text += text[at + 1]
            at += 2
            continue
        if text[at] == "*":
            mark = "**" if text.startswith("**", at) else "*"
            end = _closing(text, at + len(mark), mark)
            if end != -1:
                flush()
                inner = replace(style, **({"bold": True} if mark == "**" else {"italic": True}))
                spans += parse(text[at + len(mark) : end], inner)
                at = end + len(mark)
                continue
            run = len(text[at:]) - len(text[at:].lstrip("*"))
            plain_text += "*" * run
            at += run
            continue
        link = _LINK.match(text, at) if text[at] == "[" and style.href is None else None
        if link and is_allowed_link(link[2]):
            flush()
            spans += parse(link[1], replace(style, href=link[2]))
            at = link.end()
            continue
        plain_text += text[at]
        at += 1
    flush()
    return merge(spans)


def plain(text: str) -> str:
    return "".join(span.text for span in parse(text))


def escape(text: str) -> str:
    return re.sub(r"([\\*\[\]])", r"\\\1", text)


def write(spans: list[Span]) -> str:
    """Turn spans back into marked text."""
    out = ""
    for span in merge(spans):
        core = span.text.strip()
        if not core or not (span.bold or span.italic or span.href):
            out += escape(span.text)
            continue
        before, after = span.text.split(core, 1)
        marked = escape(core)
        if span.href and is_allowed_link(span.href) and not re.search(r"[()]", span.href):
            marked = f"[{marked}]({span.href})"
        stars = "*" * (2 * span.bold + span.italic)
        # Two marked spans that touch would run their stars together.
        glue = out.endswith("*") and not out.endswith("\\*") and stars and not before
        out += before + (marked if glue else f"{stars}{marked}{stars}") + after
    return out
