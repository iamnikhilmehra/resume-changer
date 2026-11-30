"""Turning what the AI read into checked resume fields."""

import re
import unicodedata
import uuid
from collections.abc import Iterator
from itertools import pairwise
from typing import Any

from app import facts
from app.ai.schemas import ExtractedEntry, ExtractedResume, ExtractedSection
from app.content import inline
from app.content.inline import is_allowed_link
from app.content.models import (
    ENTRY_TYPES,
    Basics,
    Bullet,
    Entry,
    EntrySection,
    ProfileLink,
    ResumeContent,
    Section,
    SkillGroup,
    SkillSection,
    Target,
    TextSection,
    many_lines,
    one_line,
)
from app.documents.docx_reader import DocxParagraph

DEFAULT_TITLES = {"custom": "Other"}
SKILL_TYPES = ("skills", "languages")
_DATE = re.compile(r"\d{4}(-(0[1-9]|1[0-2]))?")
SHORT, LONG, SUMMARY = 200, 600, 1500
MAX_SECTIONS, MAX_ENTRIES, MAX_BULLETS, MAX_GROUPS, MAX_SKILLS = 20, 30, 20, 20, 50


# --- building fields


_LIST_ITEM = re.compile(r"\s*([•·●▪■◦○‣∙⁃➢➤►✓✔*-]|\d{1,2}[.)])\s")
_ENDS_SENTENCE = re.compile(r"[.!?:][\"'”’)]*$")


def unwrap(text: str) -> str:
    """Join lines that only wrapped at the edge of the page, as text read from a PDF does.

    Kept apart: paragraphs split by a blank line, list items, and a short line that ends a sentence.
    """
    paragraphs: list[str] = []
    for block in re.split(r"\n\s*\n", text):
        lines = [line.strip() for line in block.split("\n") if line.strip()]
        if not lines:
            continue
        longest = max(map(len, lines))
        joined = [lines[0]]
        for previous, line in pairwise(lines):
            ended_early = _ENDS_SENTENCE.search(previous) and len(previous) < 0.7 * longest
            if _LIST_ITEM.match(line) or ended_early:
                joined.append(line)
            else:
                # A word broken at its own hyphen, such as "event-" and "driven", is one word again.
                joined[-1] += ("" if re.search(r"\w-$", previous) else " ") + line
        paragraphs += joined
    return "\n".join(paragraphs)


def _clip(text: str, limit: int, *, lines: bool = False) -> str:
    text = (many_lines(text) if lines else one_line(text)).strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1].rsplit(" ", 1)[0].rstrip(" ,;*[\\") + "…"


def _plain(text: str, limit: int = SHORT) -> str:
    """For fields that do not have inline marks. The source text does, and the AI may copy them."""
    return _clip(inline.plain(text), limit)


def _plain_or_none(text: str, limit: int = SHORT) -> str | None:
    return _plain(text, limit) or None


def _link(url: str) -> str | None:
    url = url.strip()
    if re.fullmatch(r"[\w-]+(\.[\w-]+)+(/\S*)?", url):
        url = f"https://{url}"
    return url if is_allowed_link(url) and len(url) <= 1000 else None


def _bare(url: str) -> str:
    return re.sub(r"^(https?://|mailto:)(www\.)?", "", url).rstrip("/")


def _kept_bullets(entry: ExtractedEntry) -> list[str]:
    return [b for b in entry.bullets if b.strip()][:MAX_BULLETS]


def _kept_entries(section: ExtractedSection) -> list[ExtractedEntry]:
    kept = [
        e for e in section.entries
        if any(v.strip() for v in (e.title, e.organization, e.note, e.url)) or _kept_bullets(e)
    ]  # fmt: skip
    lines = [line for line in section.text.split("\n") if line.strip()]
    if not kept and lines:
        blank = {name: "" for name in ("title", "organization", "location", "start_date", "end_date")}
        kept = [ExtractedEntry(**blank, is_current=False, date_text="", url="", note="", bullets=lines, unsure=[])]
    return kept[:MAX_ENTRIES]


def _kept_groups(section: ExtractedSection) -> list[tuple[str, list[str]]]:
    groups = [(g.name, [s.strip() for s in g.skills if s.strip()]) for g in section.groups]
    groups = [(name, skills) for name, skills in groups if skills]
    if not groups and section.text.strip():
        groups = [("", [s.strip() for s in re.split(r"[,;\n•|]", section.text) if s.strip()])]
    return groups[:MAX_GROUPS]


def _kept_sections(extracted: ExtractedResume) -> Iterator[ExtractedSection]:
    """The sections that end up in the resume, in order. Building and checking both go through here."""
    count = 0
    for section in extracted.sections:
        if section.type == "summary":
            has_content = bool(section.text.strip())
        elif section.type in SKILL_TYPES:
            has_content = bool(_kept_groups(section))
        else:
            has_content = bool(_kept_entries(section))
        if has_content and count < MAX_SECTIONS:
            count += 1
            yield section


def _entry(source: ExtractedEntry) -> Entry:
    start, end = source.start_date.strip(), source.end_date.strip()
    date_text = source.date_text.strip()
    if source.is_current:
        end = ""
    if any(value and not _DATE.fullmatch(value) for value in (start, end)):
        shown = " – ".join(part for part in (start, "Present" if source.is_current else end) if part)
        date_text, start, end = date_text or shown, "", ""
    return Entry(
        id=uuid.uuid4(),
        hidden=False,
        title=_plain_or_none(source.title),
        organization=_plain_or_none(source.organization),
        location=_plain_or_none(source.location),
        start_date=start or None,
        end_date=end or None,
        is_current=source.is_current,
        date_text=_plain_or_none(date_text),
        url=_link(source.url),
        note=_clip(source.note, LONG) or None,
        bullets=[Bullet(id=uuid.uuid4(), text=_clip(text, LONG), hidden=False) for text in _kept_bullets(source)],
    )


def _section(source: ExtractedSection) -> Section:
    title = _plain(source.title) or DEFAULT_TITLES.get(source.type, source.type.title())
    common = {"id": uuid.uuid4(), "title": title, "hidden": False}
    if source.type == "summary":
        return TextSection(type="summary", text=_clip(unwrap(source.text), SUMMARY, lines=True), **common)
    if source.type in SKILL_TYPES:
        groups = [
            SkillGroup(
                id=uuid.uuid4(),
                name=_plain_or_none(name),
                skills=[_plain(s, 100) for s in skills[:MAX_SKILLS]],
                hidden=False,
            )
            for name, skills in _kept_groups(source)
        ]
        return SkillSection(type=source.type, groups=groups, **common)
    return EntrySection(type=source.type, entries=[_entry(e) for e in _kept_entries(source)], **common)


def build_content(extracted: ExtractedResume) -> ResumeContent:
    basics = extracted.basics
    links = [(link.label, _link(link.url)) for link in basics.links]
    return ResumeContent(
        basics=Basics(
            full_name=_plain_or_none(basics.full_name),
            headline=_plain_or_none(basics.headline),
            email=_plain_or_none(basics.email),
            phone=_plain_or_none(basics.phone),
            location=_plain_or_none(basics.location),
            links=[
                ProfileLink(id=uuid.uuid4(), label=_plain(label) or _clip(_bare(url), SHORT), url=url)
                for label, url in links
                if url
            ][:10],
        ),
        sections=[_section(s) for s in _kept_sections(extracted)],
    )


# --- flags


def _flag(reason: str, message: str, **place: Any) -> dict[str, Any]:
    return {
        "id": str(uuid.uuid4()),
        "target": Target(**place).model_dump(mode="json"),
        "reason": reason,
        "message": message,
    }


def _squash(text: str) -> str:
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", text)).lower()


class _Source:
    def __init__(self, text: str):
        self._text = _squash(text)
        self._words = set(re.findall(r"\w{3,}", unicodedata.normalize("NFKC", text).lower()))
        self._years = set(re.findall(r"\d{4}", text))

    def has(self, text: str) -> bool:
        plain = inline.plain(text)
        if _squash(plain) in self._text:
            return True
        words = re.findall(r"\w{3,}", unicodedata.normalize("NFKC", plain).lower())
        return bool(words) and sum(w in self._words for w in words) / len(words) >= 0.85

    def has_year(self, date: str) -> bool:
        return date[:4] in self._years


def _texts(content: ResumeContent) -> Iterator[tuple[str, dict[str, Any]]]:
    """Every piece of text, with where it is."""
    for name in ("full_name", "headline", "email", "phone", "location"):
        value = getattr(content.basics, name)
        if value:
            yield value, {"field": name}
    for section in content.sections:
        here = {"section_id": section.id}
        if section.type == "summary":
            yield section.text, here | {"field": "text"}
        elif section.type in SKILL_TYPES:
            for group in section.groups:
                yield ", ".join(group.skills), here | {"group_id": group.id, "field": "skills"}
        else:
            for entry in section.entries:
                place = here | {"entry_id": entry.id}
                for name in ("title", "organization", "location", "note"):
                    value = getattr(entry, name)
                    if value:
                        yield value, place | {"field": name}
                for bullet in entry.bullets:
                    yield bullet.text, place | {"bullet_id": bullet.id, "field": "text"}


def _was_cut(extracted: ExtractedResume) -> bool:
    for section in extracted.sections:
        if len(section.text) > SUMMARY or len(section.entries) > MAX_ENTRIES or len(section.groups) > MAX_GROUPS:
            return True
        for entry in section.entries:
            if len(entry.bullets) > MAX_BULLETS or any(len(b.strip()) > LONG for b in entry.bullets):
                return True
    return len(extracted.sections) > MAX_SECTIONS


def _missing(content: ResumeContent) -> list[dict[str, Any]]:
    flags = []
    if not content.basics.full_name:
        flags.append(_flag("missing", "We could not find a name.", field="full_name"))
    if not content.basics.email and not content.basics.phone:
        flags.append(_flag("missing", "We could not find an email or phone number.", field="email"))
    for section in content.sections:
        for entry in section.entries if section.type == "experience" else []:
            if not (entry.start_date or entry.end_date or entry.date_text):
                place = {"section_id": section.id, "entry_id": entry.id, "field": "start_date"}
                flags.append(_flag("missing", "We could not find the dates for this job.", **place))
    return flags


def _unsure(content: ResumeContent, extracted: ExtractedResume) -> list[dict[str, Any]]:
    message = "We were not sure about this. Please check it."
    flags = [
        _flag("unsure", message, field=name)
        for name in dict.fromkeys(extracted.basics.unsure)
        if name in ("full_name", "headline", "email", "phone", "location")
    ]
    allowed = set(Entry.model_fields) - {"id", "hidden"}
    for section, source in zip(content.sections, _kept_sections(extracted), strict=True):
        if section.type not in ENTRY_TYPES:
            continue
        for entry, read in zip(section.entries, _kept_entries(source), strict=True):
            for name in dict.fromkeys(read.unsure):
                if name in allowed:
                    place = {"section_id": section.id, "entry_id": entry.id, "field": name}
                    flags.append(_flag("unsure", message, **place))
    return flags


def find_flags(content: ResumeContent, extracted: ExtractedResume, source_text: str | None) -> list[dict[str, Any]]:
    """What the user should look at. An empty source means the file is a picture with no text in it."""
    flags = _missing(content) + _unsure(content, extracted)
    if _was_cut(extracted):
        flags.append(_flag("unsure", "Some text was too long and was shortened."))
    if source_text is None:
        return flags
    if not source_text.strip():
        flags.append(_flag("unsure", "This file is a picture without any text. Please check every field."))
        return flags
    source = _Source(source_text)
    flagged = {(str(f["target"])) for f in flags}
    for text, place in _texts(content):
        if not source.has(text):
            flag = _flag("unsure", "We could not find these words in your file. Please check them.", **place)
            if str(flag["target"]) not in flagged:
                flags.append(flag)
    for section in content.sections:
        for entry in getattr(section, "entries", []):
            for name in ("start_date", "end_date"):
                value = getattr(entry, name)
                if value and not source.has_year(value):
                    place = {"section_id": section.id, "entry_id": entry.id, "field": name}
                    flags.append(
                        _flag("unsure", "We could not find this year in your file. Please check it.", **place)
                    )
    return flags


def find_summary_flags(content: ResumeContent, extracted: ExtractedResume, summary: str) -> list[dict[str, Any]]:
    """The AI may rephrase what the user wrote, but a fact the user did not write is flagged."""
    flags = [_flag("missing", _clip(question, 300)) for question in extracted.questions[:10] if question.strip()]
    flags += _missing(content) + _unsure(content, extracted)
    for text, place in _texts(content):
        plain = inline.plain(text)
        added = facts.new_numbers(plain, summary) + facts.new_terms(plain, summary, [])
        for fact in added:
            message = f"“{fact.text}” was not in what you wrote. Keep it only if it is true."
            flags.append(_flag("unsure", message, **place))
    return flags


# --- finding the same text in the Word file


class _Finder:
    def __init__(self, paragraphs: list[DocxParagraph]):
        self._all = paragraphs
        self._whole = [_squash(p.text) for p in paragraphs]
        self._plain = [re.sub(r"\s+", " ", p.text).lower() for p in paragraphs]
        self._used: set[int] = set()

    def whole(self, text: str, start: int) -> int | None:
        """The paragraph that is exactly this text, looking onwards from `start` first."""
        wanted = _squash(inline.plain(text))
        order = [*range(start, len(self._all)), *range(start)]
        for index in order:
            if wanted and index not in self._used and self._whole[index] == wanted:
                self._used.add(index)
                return index
        return None

    def containing(self, texts: list[str], start: int) -> int | None:
        wanted = [re.sub(r"\s+", " ", inline.plain(t)).strip().lower() for t in texts]
        for index in [*range(start, len(self._all)), *range(start)]:
            if all(w and w in self._plain[index] for w in wanted):
                return index
        return None

    def place(self, index: int) -> str:
        return self._all[index].place


def map_to_paragraphs(content: ResumeContent, paragraphs: list[DocxParagraph]) -> dict[str, str]:
    """Where each field sits in the Word file, for the fields that can be found."""
    finder = _Finder(paragraphs)
    places: dict[str, str] = {}

    def note(key: str, index: int | None, at: int) -> int:
        if index is None:
            return at
        places[key] = finder.place(index)
        return index

    for name in ("full_name", "headline", "email", "phone", "location"):
        value = getattr(content.basics, name)
        if value:
            note(f"basics:{name}", finder.containing([value], 0), 0)
    at = 0
    for section in content.sections:
        at = note(f"{section.id}:title", finder.whole(section.title, at), at)
        if section.type == "summary":
            at = note(f"{section.id}:text", finder.whole(section.text, at), at)
        elif section.type in SKILL_TYPES:
            for group in section.groups:
                found = finder.containing(group.skills, at)
                note(f"{group.id}:skills", found, at)
                if group.name:
                    note(f"{group.id}:name", finder.containing([group.name], at), at)
        else:
            for entry in section.entries:
                heading = at
                for name in ("title", "organization", "location", "note"):
                    value = getattr(entry, name)
                    if value:
                        found = finder.containing([value], at)
                        note(f"{entry.id}:{name}", found, at)
                        heading = max(heading, found or 0)
                for bullet in entry.bullets:
                    heading = note(f"{bullet.id}:text", finder.whole(bullet.text, heading), heading)
                at = heading
    return places


def keep_look_problem(content: ResumeContent, places: dict[str, str]) -> str | None:
    """Why the design cannot be kept, or None if it can."""
    wanted = []
    for section in content.sections:
        if section.type == "summary":
            wanted.append(f"{section.id}:text")
        for entry in getattr(section, "entries", []):
            wanted += [f"{b.id}:text" for b in entry.bullets]
        wanted += [f"{g.id}:skills" for g in getattr(section, "groups", [])]
    found = sum(key in places for key in wanted)
    if not wanted or found / len(wanted) < 0.8:
        return "We could not match enough of the text to its place in your Word file."
    return None
