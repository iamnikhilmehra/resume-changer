"""Comparing a resume with a job, checking the AI's suggestions, and applying the accepted ones."""

import re
import unicodedata
import uuid
from dataclasses import dataclass
from typing import Any

from app import facts
from app.ai.schemas import CoverageDraft, CoverageReport, SuggestionDraft
from app.content import inline
from app.content.models import ResumeContent, Target, many_lines, one_line

FLAG_CODES = {
    "number": "new_number",
    "skill": "new_skill",
    "organization": "new_organization",
    "claim": "new_claim",
}
LIMITS = {"headline": 200, "bullet": 600, "summary": 1500}


# --- what the AI sees


@dataclass(frozen=True)
class Place:
    target: Target
    kind: str  # headline, summary, section, entry, bullet, group
    text: str = ""  # the marked text, for places that can be rewritten
    children: tuple[str, ...] = ()  # labels of the visible children, in order


@dataclass(frozen=True)
class Outline:
    """The visible resume as text, where every part has a short label the AI can point at.

    Names and contact details are left out: they are not needed, and they are personal.
    """

    text: str
    places: dict[str, Place]

    def label_of(self, identifier: uuid.UUID) -> str | None:
        for label, place in self.places.items():
            if identifier in (place.target.bullet_id, place.target.group_id, place.target.entry_id):
                return label
        return None


def build_outline(content: ResumeContent) -> Outline:
    lines: list[str] = []
    places: dict[str, Place] = {}
    counts: dict[str, int] = {}

    def add(prefix: str, indent: int, shown: str, kind: str, target: Target, **more: Any) -> str:
        counts[prefix] = counts.get(prefix, 0) + 1
        label = f"{prefix}{counts[prefix]}"
        places[label] = Place(target, kind, **more)
        lines.append(f"{'  ' * indent}[{label}] {re.sub(r'\s+', ' ', shown).strip()}")
        return label

    if content.basics.headline:
        add(
            "h", 0, content.basics.headline, "headline", Target(field="headline"),
            text=inline.escape(content.basics.headline),
        )  # fmt: skip
    for section in content.sections:
        if section.hidden:
            continue
        section_target = Target(section_id=section.id)
        section_label = add("s", 0, f"{section.type.upper()}: {section.title}", "section", section_target)
        children: list[str] = []
        if section.type == "summary":
            add(
                "t", 1, section.text, "summary", Target(section_id=section.id, field="text"),
                text=section.text,
            )  # fmt: skip
        elif section.type in ("skills", "languages"):
            for group in section.groups:
                if group.hidden:
                    continue
                name = f"{group.name}: " if group.name else ""
                target = Target(section_id=section.id, group_id=group.id)
                children.append(add("g", 1, name + ", ".join(group.skills), "group", target))
        else:
            for entry in section.entries:
                if entry.hidden:
                    continue
                dates = entry.date_text or " to ".join(
                    d for d in (entry.start_date, "now" if entry.is_current else entry.end_date) if d
                )
                shown = " | ".join(p for p in (entry.title, entry.organization, dates, entry.note) if p)
                target = Target(section_id=section.id, entry_id=entry.id)
                entry_label = add("e", 1, shown, "entry", target)
                children.append(entry_label)
                bullets = [
                    add(
                        "b", 2, bullet.text, "bullet",
                        Target(section_id=section.id, entry_id=entry.id, bullet_id=bullet.id, field="text"),
                        text=bullet.text,
                    )
                    for bullet in entry.bullets
                    if not bullet.hidden
                ]  # fmt: skip
                places[entry_label] = Place(target, "entry", children=tuple(bullets))
        places[section_label] = Place(section_target, "section", children=tuple(children))
    return Outline("\n".join(lines), places)


def full_text(content: ResumeContent) -> str:
    """Everything the resume says, hidden parts included: those are still the user's own words."""
    parts = [content.basics.headline, content.basics.location]
    for section in content.sections:
        parts.append(section.title)
        if section.type == "summary":
            parts.append(section.text)
        for group in getattr(section, "groups", []):
            parts += [group.name, ", ".join(group.skills)]
        for entry in getattr(section, "entries", []):
            parts += [entry.title, entry.organization, entry.location, entry.note, entry.date_text]
            parts += [entry.start_date, entry.end_date]
            parts += [b.text for b in entry.bullets]
    return "\n".join(inline.plain(p) for p in parts if p)


# --- coverage


def check_coverage(
    report: CoverageReport, outline: Outline, requirements: list[dict[str, Any]]
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """(coverage, gaps). A claim that a requirement is met counts only if it points at something real."""
    drafts: dict[int, CoverageDraft] = {}
    for draft in report.items:
        drafts.setdefault(draft.requirement, draft)
    items, gaps = [], []
    for number, requirement in enumerate(requirements, 1):
        draft = drafts.get(number)
        labels = dict.fromkeys(draft.evidence if draft else [])
        evidence = [outline.places[x].target.model_dump(mode="json") for x in labels if x in outline.places]
        status = draft.status if draft and evidence else "missing"
        note = one_line(draft.note).strip()[:300] if draft else ""
        items.append(
            {
                "requirement_id": requirement["id"],
                "status": status,
                "evidence": evidence[:5] if status != "missing" else [],
                "note": note or None,
            }
        )
        if status == "missing":
            asked = one_line(draft.question).strip()[:300] if draft else ""
            default = "Do you have experience with this? If so, add where and how in the editor."
            gaps.append({"requirement_id": requirement["id"], "question": asked or default})
    covered = sum(item["status"] == "covered" for item in items)
    return {"covered": covered, "total": len(items), "items": items}, gaps


# --- suggestions


def _message(code: str, text: str) -> str:
    if code == "new_claim":
        return f"“{text}” says more than your original text. Accept only if it is true."
    return f"{text} was not in your resume. Accept only if it is true."


def _has_term(term: str, known: str) -> bool:
    """Whether the words appear as whole words. "Java" is not shown by "JavaScript"."""
    words = [re.escape(w) for w in unicodedata.normalize("NFKC", term).split()]
    if not words:
        return True
    pattern = rf"(?<![\w+#&'’]){r'\s+'.join(words)}s?(?![\w+#&])"
    return re.search(pattern, unicodedata.normalize("NFKC", known), re.IGNORECASE) is not None


def _as_written(text: str, plain: str) -> str:
    """The same words as they stand in the text, where lookalike letters were read as ordinary ones."""
    read, origin = "", []
    for index, character in enumerate(plain):
        simple = unicodedata.normalize("NFKC", character)
        read += simple
        origin += [index] * len(simple)
    at = read.find(text)
    return plain[origin[at] : origin[at + len(text) - 1] + 1] if at != -1 and text else text


def _shown(text: str, after: str, plain: str) -> list[str]:
    """How a fact is named in its flag: findable in the new text if possible, but never left out."""
    written = _as_written(text, plain)
    if written in after:
        return [written]
    words = written.split()
    return words if len(words) > 1 and all(word in after for word in words) else [written]


def find_flags(
    after: str, before: str, known: str, keywords: list[str], draft: SuggestionDraft
) -> list[dict[str, str]]:
    """Facts in the new text that the user never wrote, from plain rules and from what the AI admits."""
    plain = inline.plain(after)
    found: dict[str, tuple[str, str]] = {}
    for fact in draft.added_facts:
        wanted = fact.text.strip()
        if wanted and not _has_term(wanted, known):
            match = re.search(re.escape(wanted), plain, re.IGNORECASE)
            text = match[0] if match else one_line(wanted)[:100]
            found[text.lower()] = (FLAG_CODES[fact.kind], text)
    ruled = facts.new_numbers(plain, known) + facts.new_terms(plain, known, keywords)
    ruled += facts.bigger_claims(plain, before)
    for fact in ruled:
        if not any(fact.text.lower() in text for text in found):
            found[fact.text.lower()] = (fact.code, fact.text)
    return [
        {"code": code, "text": shown, "message": _message(code, shown)}
        for code, text in found.values()
        for shown in _shown(text, after, plain)
    ]


@dataclass(frozen=True)
class Checked:
    type: str
    target: dict[str, Any]
    change: dict[str, Any]
    reason: str
    requirement_ids: list[str]
    flags: list[dict[str, str]]


def _id_of(place: Place) -> uuid.UUID | None:
    target = place.target
    return target.bullet_id or target.group_id or target.entry_id or target.section_id


def _children(content: ResumeContent, target: Target) -> list[Any]:
    for section in content.sections:
        if section.id != target.section_id:
            continue
        if target.entry_id is None:
            return getattr(section, "entries", None) or getattr(section, "groups", [])
        for entry in getattr(section, "entries", []):
            if entry.id == target.entry_id:
                return entry.bullets
    return []


def _new_order(content: ResumeContent, outline: Outline, draft: SuggestionDraft) -> dict[str, Any] | None:
    """The AI orders the visible children. Hidden ones keep their position."""
    place = outline.places[draft.target]
    if len(place.children) < 2 or sorted(draft.order) != sorted(place.children):
        return None
    visible = [_id_of(outline.places[label]) for label in place.children]
    wanted = iter([_id_of(outline.places[label]) for label in draft.order])
    before = [child.id for child in _children(content, place.target)]
    after = [next(wanted) if identifier in visible else identifier for identifier in before]
    if before == after:
        return None
    return {"before": [str(i) for i in before], "after": [str(i) for i in after]}


def _change(content: ResumeContent, outline: Outline, draft: SuggestionDraft) -> dict[str, Any] | None:
    """The change in stored form, or None if the suggestion cannot be used."""
    place = outline.places.get(draft.target)
    if place is None:
        return None
    if draft.type == "reorder":
        return _new_order(content, outline, draft)
    if draft.type == "hide":
        return {} if place.kind in ("section", "entry", "bullet", "group") else None
    if draft.type == "rewrite":
        after = many_lines(draft.after).strip() if place.kind == "summary" else one_line(draft.after).strip()
        if place.kind not in LIMITS or not after or len(after) > LIMITS[place.kind]:
            return None
        if inline.plain(after) == inline.plain(place.text):
            return None
        before = inline.plain(place.text) if place.kind == "headline" else place.text
        return {"before": before, "after": inline.plain(after) if place.kind == "headline" else after}
    skill = inline.plain(one_line(draft.after)).strip()
    if place.kind != "group" or not skill or len(skill) > 100:
        return None
    for section in content.sections:
        for group in getattr(section, "groups", []):
            if skill.lower() in (s.lower() for s in group.skills):
                return None
    return {"after": skill}


def check_suggestions(
    drafts: list[SuggestionDraft],
    content: ResumeContent,
    outline: Outline,
    requirements: list[dict[str, Any]],
) -> list[Checked]:
    """Keep the suggestions that can really be carried out, with their flags."""
    known = full_text(content)
    keywords = [k for r in requirements for k in r["keywords"]]
    taken: set[tuple[str, str]] = set()
    checked: list[Checked] = []
    for draft in drafts[:40]:
        change = _change(content, outline, draft)
        # One text gets one suggestion: not two rewrites, and not a rewrite and a hide.
        slot = {"rewrite": "text", "hide": "text", "reorder": "order"}.get(draft.type, "skill:")
        key = (draft.target, slot + (change or {}).get("after", "").lower() if slot == "skill:" else slot)
        if change is None or key in taken:
            continue
        taken.add(key)
        flags = []
        if draft.type == "rewrite":
            flags = find_flags(change["after"], change["before"], known, keywords, draft)
        elif draft.type == "add_skill" and not _has_term(change["after"], known):
            skill = change["after"]
            flags = [{"code": "new_skill", "text": skill, "message": _message("new_skill", skill)}]
        numbers = [n for n in dict.fromkeys(draft.requirements) if 1 <= n <= len(requirements)]
        checked.append(
            Checked(
                type=draft.type,
                target=outline.places[draft.target].target.model_dump(mode="json"),
                change=change,
                reason=one_line(draft.reason).strip()[:300] or "Fits the job better.",
                requirement_ids=[requirements[n - 1]["id"] for n in numbers],
                flags=flags,
            )
        )
    return checked


# --- applying


@dataclass(frozen=True)
class Accepted:
    type: str
    target: Target
    change: dict[str, Any]
    edited_text: str | None


def _find(content: ResumeContent, target: Target) -> Any:
    for section in content.sections:
        if section.id != target.section_id:
            continue
        if target.group_id:
            return next((g for g in getattr(section, "groups", []) if g.id == target.group_id), None)
        if target.entry_id is None:
            return section
        for entry in getattr(section, "entries", []):
            if entry.id == target.entry_id:
                if target.bullet_id is None:
                    return entry
                return next((b for b in entry.bullets if b.id == target.bullet_id), None)
    return None


def apply_suggestions(data: dict[str, Any], accepted: list[Accepted]) -> ResumeContent:
    content = ResumeContent.model_validate(data)
    # Text first, order last, so nothing is looked up after it has moved.
    order = {"rewrite": 0, "add_skill": 1, "hide": 2, "reorder": 3}
    for item in sorted(accepted, key=lambda a: order[a.type]):
        if item.type == "reorder":
            children = _children(content, item.target)
            position = {identifier: n for n, identifier in enumerate(item.change["after"])}
            children.sort(key=lambda child: position.get(str(child.id), len(position)))
            continue
        text = item.edited_text or item.change.get("after", "")
        if item.target.section_id is None:
            content.basics.headline = text
            continue
        part = _find(content, item.target)
        if item.type == "rewrite":
            part.text = text
        elif item.type == "add_skill":
            part.skills.append(text)
        else:
            part.hidden = True
    return ResumeContent.model_validate(content.to_json())
