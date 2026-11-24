"""Changing text inside the user's own Word file.

Only what changed is touched. Anything that cannot be placed safely is reported instead of guessed.
"""

import copy
import difflib
import io
import re
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import pairwise
from typing import Any

from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.text.run import Run as WordRun

from app.content import inline
from app.content.models import Bullet, Entry, ResumeContent, Section, SkillGroup
from app.documents.docx_text import TextPiece, is_on, open_docx, paragraphs, pieces

Style = tuple[bool, bool] | None  # (bold, italic), or None to leave as it is


@dataclass
class _Char:
    text: str
    piece: TextPiece
    style: Style = None


# --- text inside one paragraph


def _find(haystack: str, needle: str) -> tuple[int, int] | None:
    """Where the words are, allowing for different spacing and letter case."""
    words = needle.split()
    if not words:
        return None
    pattern = r"\s+".join(map(re.escape, words))
    match = re.search(pattern, haystack) or re.search(pattern, haystack, re.IGNORECASE)
    return match.span() if match else None


def _split_runs(paragraph: Any) -> None:
    """Give each piece of text its own run, so each can be changed without touching the others."""
    for run in list(paragraph.iter(qn("w:r"))):
        parts = [child for child in run if child.tag != qn("w:rPr")]
        if len(parts) < 2 or next(run.iterancestors(qn("w:p")), None) is not paragraph:
            continue
        properties = run.find(qn("w:rPr"))
        at = run
        for part in parts[1:]:
            extra = OxmlElement("w:r")
            if properties is not None:
                extra.append(copy.deepcopy(properties))
            extra.append(part)
            at.addnext(extra)
            at = extra


def _tokens(text: str) -> list[str]:
    return re.findall(r"\s+|\w+|[^\w\s]", text)


def _styles(marked: str) -> list[tuple[str, Style]]:
    return [(char, (s.bold, s.italic)) for s in inline.parse(marked) for char in s.text]


def _blend(old: list[_Char], marked: str, *, styled: bool) -> list[_Char]:
    """The new characters, each with the formatting of the old text it replaces."""
    target = _styles(marked)
    new_text = "".join(char for char, _ in target)
    old_tokens, new_tokens = _tokens("".join(c.text for c in old)), _tokens(new_text)
    out: list[_Char] = []
    old_at = new_at = 0

    def donor() -> TextPiece:
        """Formatting for new words: what they replace, or else the text around them."""
        nearby = [*old[old_at : old_at + 1], *reversed(out), *old[old_at:], *old]
        usable = [c.piece for c in nearby if c.piece.child.tag == qn("w:t")]
        outside_links = [p for p in usable if p.link is None]
        return (outside_links or usable)[0]

    matcher = difflib.SequenceMatcher(None, old_tokens, new_tokens, autojunk=False)
    for action, i1, i2, j1, j2 in matcher.get_opcodes():
        old_length = sum(map(len, old_tokens[i1:i2]))
        new_length = sum(map(len, new_tokens[j1:j2]))
        source = donor() if action in ("insert", "replace") else None
        for offset in range(new_length):
            char, style = target[new_at + offset]
            piece = old[old_at + offset].piece if action == "equal" else source
            out.append(_Char(char, piece, style if styled else None))
        old_at, new_at = old_at + old_length, new_at + new_length
    return out


def _set_run_text(child: Any, text: str) -> None:
    child.text = text
    child.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")


def _write(chars: list[_Char], original: list[TextPiece]) -> None:
    """Put the characters back, one group of equal formatting per run."""
    groups: dict[int, list[tuple[str, Style]]] = {id(p.child): [] for p in original}
    for char in chars:
        group = groups[id(char.piece.child)]
        if group and group[-1][1] == char.style:
            group[-1] = (group[-1][0] + char.text, char.style)
        else:
            group.append((char.text, char.style))
    for piece in original:
        group = groups[id(piece.child)]
        if piece.child.tag != qn("w:t"):
            if not group:
                piece.run.getparent().remove(piece.run)
            continue
        template = copy.deepcopy(piece.run)
        runs = [piece.run] + [copy.deepcopy(template) for _ in group[1:]]
        at = piece.run
        for run in runs[1:]:
            at.addnext(run)
            at = run
        for run, (text, style) in zip(runs, group or [("", None)], strict=True):
            _set_run_text(run.find(qn("w:t")), text)
            if style is not None:
                word_run = WordRun(run, None)
                if is_on(run, "w:b") != style[0]:
                    word_run.bold = style[0] or None
                if is_on(run, "w:i") != style[1]:
                    word_run.italic = style[1] or None


def set_text(paragraph: Any, old: str, marked: str) -> bool:
    """Replace `old` inside the paragraph. False if it is not there."""
    if _find("".join(p.text for p in pieces(paragraph)), old) is None:
        return False
    _split_runs(paragraph)
    original = list(pieces(paragraph))
    chars = [_Char(char, piece) for piece in original for char in piece.text]
    start, end = _find("".join(c.text for c in chars), old)
    visible = [p for p in original if p.text.strip()]
    whole_bold = all(is_on(p.run, "w:b") for p in visible)
    whole_italic = all(is_on(p.run, "w:i") for p in visible)
    blended = _blend(chars[start:end], marked, styled=not (whole_bold or whole_italic))
    _write(chars[:start] + blended + chars[end:], original)
    return True


# --- paragraphs


def _clear(paragraph: Any) -> None:
    for piece in list(pieces(paragraph)):
        if piece.run.getparent() is not None:
            piece.run.getparent().remove(piece.run)


def _remove(paragraph: Any) -> None:
    parent = paragraph.getparent()
    if parent is None:
        return
    is_alone = len(parent.findall(qn("w:p"))) == 1
    ends_section = paragraph.find(f"{qn('w:pPr')}/{qn('w:sectPr')}") is not None
    if ends_section or (is_alone and parent.tag != qn("w:body")):
        _clear(paragraph)  # a table cell must keep a paragraph
    else:
        parent.remove(paragraph)


def _same_parent(elements: list[Any]) -> bool:
    parents = [e.getparent() for e in elements]
    return bool(parents) and all(p is parents[0] for p in parents)


class _Editor:
    def __init__(self, data: bytes, before: ResumeContent, places: dict[str, str], after: ResumeContent):
        self.document = open_docx(data)
        self._before, self._after, self._places = before, after, places
        self._elements = {place: element for place, element, _ in paragraphs(self.document)}
        self._owners: dict[str, set[str]] = {}
        for key, place in places.items():
            self._owners.setdefault(place, set()).add(key.split(":")[0])
        self.problems: list[str] = []

    def problem(self, text: str) -> None:
        if text not in self.problems:
            self.problems.append(text)

    def at(self, key: str) -> Any | None:
        place = self._places.get(key)
        return self._elements.get(place) if place else None

    # --- whole parts

    def take_out(self, owners: set[str], label: str) -> None:
        """Remove every paragraph that belongs only to these parts, and unmatched lines between them."""
        mine = [place for place, who in self._owners.items() if who <= owners]
        if not mine or any(who & owners and not who <= owners for who in self._owners.values()):
            self.problem(label)
        elements = [self._elements[place] for place in mine]
        for element in self._between(elements):
            _remove(element)
        for element in elements:
            _remove(element)

    def _between(self, elements: list[Any]) -> list[Any]:
        """Paragraphs lying between the given ones that no other part has claimed."""
        if not _same_parent(elements):
            return []
        siblings = list(elements[0].getparent())
        positions = [siblings.index(e) for e in elements]
        claimed = {id(self._elements[place]) for place in self._owners}
        return [
            node
            for node in siblings[min(positions) : max(positions)]
            if node.tag == qn("w:p") and id(node) not in claimed
        ]

    # --- fields

    def field(self, key: str, old: str | None, new: str | None, label: str, *, marked: bool = False) -> None:
        if (old or "") == (new or ""):
            return
        element = self.at(key)
        if element is None or not old or not new or not new.strip():
            self.problem(label)
            return
        old_text = inline.plain(old) if marked else old
        new_text = re.sub(r"\s*\n\s*", " ", new) if marked else inline.escape(new)
        if not set_text(element, old_text, new_text):
            self.problem(label)

    # --- walking the resume

    def run(self) -> None:
        before, after = self._before, self._after
        for name, label in (
            ("full_name", "Your name"), ("headline", "Your headline"), ("email", "Your email"),
            ("phone", "Your phone number"), ("location", "Your location"),
        ):  # fmt: skip
            self.field(f"basics:{name}", getattr(before.basics, name), getattr(after.basics, name), label)
        if before.basics.links != after.basics.links:
            self.problem("Your links")

        new_sections = {s.id: s for s in after.sections}
        for old in before.sections:
            new = new_sections.get(old.id)
            if new is None or new.hidden:
                self.take_out(set(_owner_ids(old)), f"Hiding “{old.title}”")
            else:
                self._section(old, new)
        old_ids = [s.id for s in before.sections]
        for section in after.sections:
            if section.id not in old_ids and not section.hidden:
                self.problem(f"The new section “{section.title}”")
        if [i for i in old_ids if i in new_sections] != [s.id for s in after.sections if s.id in old_ids]:
            self.problem("The new order of sections")

    def _section(self, old: Section, new: Section) -> None:
        self.field(f"{old.id}:title", old.title, new.title, f"The title “{new.title}”")
        if old.type == "summary":
            self.field(f"{old.id}:text", old.text, new.text, f"“{new.title}”", marked=True)
        elif old.type in ("skills", "languages"):
            self._groups(old.groups, new.groups, new.title)
        else:
            self._entries(old.entries, new.entries, new.title)

    def _groups(self, before: list[SkillGroup], after: list[SkillGroup], title: str) -> None:
        new_groups = {g.id: g for g in after}
        for old in before:
            new, label = new_groups.get(old.id), old.name or title
            if new is None or new.hidden:
                self.take_out({str(old.id)}, f"Hiding “{label}”")
                continue
            self.field(f"{old.id}:name", old.name, new.name, f"The group name “{new.name}”")
            if old.skills != new.skills:
                self._skills(old, new, f"The skills in “{label}”")
        if any(g.id not in {o.id for o in before} and not g.hidden for g in after):
            self.problem(f"A new group in “{title}”")

    def _skills(self, old: SkillGroup, new: SkillGroup, label: str) -> None:
        element = self.at(f"{old.id}:skills")
        if element is None or not new.skills:
            self.problem(label)
            return
        text = "".join(p.text for p in pieces(element))
        spans = [_find(text, skill) for skill in old.skills]
        if None in spans or any(a[1] > b[0] for a, b in pairwise(spans)):
            self.problem(label)
            return
        separator = text[spans[0][1] : spans[1][0]] if len(spans) > 1 else ", "
        listed = text[spans[0][0] : spans[-1][1]]
        if not set_text(element, listed, inline.escape(separator.join(new.skills))):
            self.problem(label)

    def _entries(self, before: list[Entry], after: list[Entry], title: str) -> None:
        new_entries = {e.id: e for e in after}
        for old in before:
            new, label = new_entries.get(old.id), old.title or old.organization or title
            if new is None or new.hidden:
                self.take_out(set(_entry_ids(old)), f"Hiding “{label}”")
                continue
            for name in ("title", "organization", "location"):
                self.field(f"{old.id}:{name}", getattr(old, name), getattr(new, name), f"The {name} of “{label}”")
            self.field(f"{old.id}:note", old.note, new.note, f"The note of “{label}”", marked=True)
            dates = ("start_date", "end_date", "is_current", "date_text")
            if any(getattr(old, d) != getattr(new, d) for d in dates):
                self.problem(f"The dates of “{label}”")
            if old.url != new.url:
                self.problem(f"The link of “{label}”")
            self._bullets(old, new, label)
        old_ids = [e.id for e in before]
        if any(e.id not in old_ids and not e.hidden for e in after):
            self.problem(f"A new entry in “{title}”")
        if [i for i in old_ids if i in new_entries] != [e.id for e in after if e.id in old_ids]:
            self.problem(f"The new order in “{title}”")

    def _bullets(self, old: Entry, new: Entry, label: str) -> None:
        wanted = [b for b in new.bullets if not b.hidden and b.text.strip()]
        old_bullets = {b.id: b for b in old.bullets}
        for bullet in wanted:
            earlier = old_bullets.get(bullet.id)
            if earlier:
                self.field(f"{bullet.id}:text", earlier.text, bullet.text, f"A bullet of “{label}”", marked=True)
        elements = {b.id: self.at(f"{b.id}:text") for b in old.bullets}
        kept_ids = {b.id for b in wanted}
        for bullet in old.bullets:
            if bullet.id not in kept_ids:
                if elements[bullet.id] is None:
                    self.problem(f"Hiding a bullet of “{label}”")
                elif len(self._owners[self._places[f"{bullet.id}:text"]]) == 1:
                    _remove(elements[bullet.id])
                else:
                    self.problem(f"Hiding a bullet of “{label}”")
        old_order = [b.id for b in old.bullets if b.id in kept_ids]
        new_order = [b.id for b in wanted]
        if old_order != new_order:
            self._arrange(old, wanted, elements, label)

    def _arrange(self, old: Entry, wanted: list[Bullet], elements: dict[Any, Any], label: str) -> None:
        """Put the bullets in their new order, with new ones copied from a neighbour."""
        present = [elements[b.id] for b in old.bullets if elements[b.id] is not None]
        in_place = [e for e in present if e.getparent() is not None and any(
            elements.get(b.id) is e for b in wanted)]  # fmt: skip
        if not _same_parent(in_place):
            self.problem(f"The bullets of “{label}”")
            return
        parent = in_place[0].getparent()
        positions = [list(parent).index(e) for e in in_place]
        if max(positions) - min(positions) + 1 != len(in_place):
            self.problem(f"The bullets of “{label}”")
            return
        sample_key = next(b for b in wanted if elements.get(b.id) is in_place[0])
        ordered = []
        for bullet in wanted:
            element = elements.get(bullet.id)
            if bullet.id in elements:
                if element is not None:
                    ordered.append(element)
                continue
            made = copy.deepcopy(in_place[0])
            if set_text(made, inline.plain(sample_key.text), bullet.text):
                ordered.append(made)
            else:
                self.problem(f"A new bullet of “{label}”")
        at = min(positions)
        for element in in_place:
            parent.remove(element)
        for offset, element in enumerate(ordered):
            parent.insert(at + offset, element)


def _entry_ids(entry: Entry) -> Iterator[str]:
    yield str(entry.id)
    yield from (str(b.id) for b in entry.bullets)


def _owner_ids(section: Section) -> Iterator[str]:
    yield str(section.id)
    for entry in getattr(section, "entries", []):
        yield from _entry_ids(entry)
    yield from (str(g.id) for g in getattr(section, "groups", []))


def apply_changes(
    data: bytes, before: ResumeContent, places: dict[str, str], after: ResumeContent
) -> tuple[bytes, list[str]]:
    """The changed file, and the changes that could not be placed."""
    editor = _Editor(data, before, places, after)
    editor.run()
    out = io.BytesIO()
    editor.document.save(out)
    return out.getvalue(), editor.problems
