"""A stand-in for the AI: simple rules, no key, no cost. For development and tests only."""

import re

from app.ai.base import Answer, ResumeSource
from app.ai.schemas import (
    AddedFact,
    CoverageDraft,
    CoverageReport,
    ExtractedBasics,
    ExtractedEntry,
    ExtractedGroup,
    ExtractedLink,
    ExtractedResume,
    ExtractedSection,
    JobFacts,
    JobRequirement,
    SuggestionDraft,
    SuggestionList,
)

HEADINGS = {
    "summary": ("summary", "profile", "objective", "about"),
    "experience": ("experience", "work experience", "employment", "work history", "professional experience"),
    "education": ("education",),
    "projects": ("projects", "personal projects"),
    "skills": ("skills", "technical skills"),
    "certifications": ("certifications", "certificates"),
    "awards": ("awards", "achievements", "honors", "honours", "accomplishments"),
    "publications": ("publications",),
    "volunteering": ("volunteering",),
    "languages": ("languages",),
}
KIND_OF = {name: kind for kind, names in HEADINGS.items() for name in names}
KNOWN_SKILLS = (
    "Python", "Java", "JavaScript", "TypeScript", "Go", "C++", "SQL", "PostgreSQL", "MySQL", "MongoDB", "Redis",
    "FastAPI", "Django", "Flask", "React", "Next.js", "Node.js", "Docker", "Kubernetes", "AWS", "Azure",
    "Google Cloud", "Kafka", "Terraform", "Linux", "Git", "GraphQL", "REST", "Excel", "Figma",
)  # fmt: skip
MONTHS = {
    m: n
    for n, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)
}
_WHEN = r"(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+)?(?:19|20)\d{2}"
_DATES = re.compile(rf"({_WHEN})(?:\s*(?:–|-|—|to)\s*({_WHEN}|present|now|current))?", re.IGNORECASE)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"\+?\d[\d\s()-]{7,}\d")
_LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)]+)\)")


def _date(text: str | None) -> str:
    found = re.match(r"(?:([a-z]{3})[a-z]*\.?\s+)?(\d{4})", text or "", re.IGNORECASE)
    if not found:
        return ""
    month = MONTHS.get((found[1] or "").lower())
    return f"{found[2]}-{month:02d}" if month else found[2]


def _blank_entry(**values) -> ExtractedEntry:
    names = ("title", "organization", "location", "start_date", "end_date", "date_text", "url", "note")
    base = {name: "" for name in names} | {"is_current": False, "bullets": [], "unsure": []}
    return ExtractedEntry(**(base | values))


def _section(kind: str, title: str, **values) -> ExtractedSection:
    return ExtractedSection(**({"type": kind, "title": title, "text": "", "entries": [], "groups": []} | values))


_BRACKETS = {"(": 1, "[": 1, ")": -1, "]": -1}
_ENDS_SENTENCE = re.compile(r"[.!?][\"'”’)]*$")
_ENDS_MIDWAY = re.compile(r"[,;:|&/(–-]$")


def _split_outside_brackets(text: str, separator: str, most: int = 0) -> list[str]:
    """Split where the separator (a pattern) is not inside brackets: "Azure (AKS, VMs)" stays whole."""
    depths, depth = [], 0
    for character in text:
        depth = max(depth + _BRACKETS.get(character, 0), 0)
        depths.append(depth)
    parts, start = [], 0
    for found in re.finditer(separator, text):
        if depths[found.start()] == 0 and not (most and len(parts) == most):
            parts.append(text[start : found.start()])
            start = found.end()
    return [part.strip() for part in [*parts, text[start:]]]


def _first_comma(text: str) -> tuple[str, str]:
    first, *rest = _split_outside_brackets(text, r",\s", most=1)
    return first, rest[0] if rest else ""


def _heading(line: str) -> str | None:
    """The kind of section a line starts. "Honors and Achievements" is one: every part of it is a known name."""
    parts = [part for part in re.split(r"\s*(?:&|\band\b|,|/)\s*", line.strip("# :").lower()) if part]
    kinds = [KIND_OF.get(part) for part in parts]
    return kinds[0] if kinds and all(kinds) else None


def _entry_dates(line: str) -> re.Match[str] | None:
    """Dates where an entry puts them: at the start or the end of its line, or a range in brackets at the end.
    A single date in brackets at the end, "Global Rank 2424 (Aug 2022)", belongs to a sentence."""
    for found in _DATES.finditer(line):
        before, after = line[: found.start()].strip(), line[found.end() :].strip()
        if not before or not after or (after == ")" and before.endswith("(") and found[2]):
            return found
    return None


def _goes_on(previous: str, line: str) -> bool:
    """Whether a line carries on the bullet above it, cut where the page ran out of width."""
    if line[:1].islower() or _ENDS_MIDWAY.search(previous):
        return True
    if _ENDS_SENTENCE.search(previous):
        return False  # "…cut MTTR 35%." and then "ML Orion: …" is a new heading
    return not (line[:1].isupper() and _entry_dates(line))


def _new_entry(line: str) -> ExtractedEntry:
    """A line that starts an entry: "Title | Organization, Location | Note" or "Title, Organization", with its
    dates taken out."""
    dates = _entry_dates(line) or _DATES.search(line)
    head = line[: dates.start()] + line[dates.end() :] if dates else line
    head = re.sub(r"\(\s*\)|\[\s*\]", "", head).strip(" \t,|–-")
    parts = _split_outside_brackets(head, r"\|")
    if len(parts) > 1:
        title, note = parts[0], " | ".join(parts[2:])
        organization, location = _first_comma(parts[1])
    else:
        (title, organization), location, note = _first_comma(head), "", ""
    end = (dates[2] or "") if dates else ""
    return _blank_entry(
        title=title,
        organization=organization,
        location=location,
        note=note,
        start_date=_date(dates[1]) if dates else "",
        end_date=_date(end),
        is_current=end.lower() in ("present", "now", "current"),
    )


def _entries(lines: list[str]) -> list[ExtractedEntry]:
    entries: list[ExtractedEntry] = []
    previous = ""
    for line in lines:
        if bullet := re.match(r"[•▪]\s*(.+)", line):
            if not entries:
                entries.append(_blank_entry())
            entries[-1].bullets.append(bullet[1])
        elif entries and entries[-1].bullets and _goes_on(previous, line):
            # A word broken at its own hyphen, such as "event-" and "driven", is one word again.
            entries[-1].bullets[-1] += ("" if re.search(r"\w-$", previous) else " ") + line
        elif not entries or entries[-1].bullets or _DATES.search(line):
            entries.append(_new_entry(line))
        elif not entries[-1].organization:
            entries[-1].organization, entries[-1].location = _first_comma(line)
        else:
            entries[-1].note = f"{entries[-1].note} | {line}" if entries[-1].note else line
        previous = line
    return entries


def _split_skills(text: str) -> list[str]:
    """Split on commas and semicolons, but not inside brackets: "Azure (AKS, VMs)" is one skill."""
    return [skill for skill in _split_outside_brackets(text, r"[,;]") if skill]


def _groups(lines: list[str]) -> list[ExtractedGroup]:
    """One group per "Name: skills" line. A line without a name continues the one above, as the page wrapped it."""
    rows: list[tuple[str, str]] = []
    for index, line in enumerate(lines):
        label, colon, rest = line.partition(":")
        following = lines[index + 1] if index + 1 < len(lines) else ""
        if colon:
            rows.append((label.strip(), rest))
        elif not re.search(r"[,;]", line) and following and ":" not in following:
            rows.append((line.strip(), ""))  # a name on a line of its own, with the skills below it
        elif rows:
            name, text = rows[-1]
            rows[-1] = (name, f"{text} {line}")
        else:
            rows.append(("", line))
    return [ExtractedGroup(name=name, skills=_split_skills(text)) for name, text in rows if _split_skills(text)]


class FakeAI:
    model = "fake"

    def _answer(self, value):
        return Answer(value, self.model)

    def read_resume(self, source: ResumeSource) -> Answer[ExtractedResume]:
        lines = [line.strip() for line in source.text.split("\n") if line.strip()]
        text = "\n".join(lines)
        basics = {"full_name": "", "headline": "", "email": "", "phone": "", "location": ""}
        if found := _EMAIL.search(text):
            basics["email"] = found[0]
        if found := _PHONE.search(text):
            basics["phone"] = found[0].strip()
        sections: list[tuple[str, str, list[str]]] = []
        for line in lines:
            kind = _heading(line)
            # Inside a skills section, "Languages" is the name of a group.
            if kind and not (kind == "languages" and sections and sections[-1][0] == "skills"):
                sections.append((kind, line.strip("# :"), []))
            elif sections:
                sections[-1][2].append(line)
            elif not basics["full_name"] and re.fullmatch(r"[^\W\d]+(?:[ .'-]+[^\W\d]+){1,3}", line):
                basics["full_name"] = line
            elif "@" in line or "|" in line:
                for part in re.split(r"[|·]|\s{2,}", line):
                    if "," in part and not re.search(r"[@\d]", part):
                        basics["location"] = part.strip()
        links = [ExtractedLink(label=m[1], url=m[2]) for m in _LINK.finditer(text)]
        made = []
        for kind, title, body in sections:
            if kind == "summary":
                made.append(_section(kind, title, text="\n".join(body)))
            elif kind in ("skills", "languages"):
                made.append(_section(kind, title, groups=_groups(body)))
            else:
                made.append(_section(kind, title, entries=_entries(body)))
        return self._answer(
            ExtractedResume(basics=ExtractedBasics(**basics, links=links, unsure=[]), sections=made, questions=[])
        )

    def read_summary(self, summary: str) -> Answer[ExtractedResume]:
        name = re.search(r"\b(?:I am|I'm|My name is)\s+([A-Z]\w+(?:\s[A-Z]\w+)+)", summary)
        company = re.search(r"\bat\s+([A-Z]\w+(?:\s[A-Z]\w+)*)", summary)
        since = re.search(rf"since\s+({_WHEN})", summary, re.IGNORECASE)
        email = _EMAIL.search(summary)
        skills = [s for s in KNOWN_SKILLS if re.search(rf"(?<!\w){re.escape(s)}(?!\w)", summary)]
        sections = [_section("summary", "Summary", text=summary.strip()[:1400])]
        if company:
            job = _blank_entry(
                title="",
                organization=company[1],
                start_date=_date(since[1]) if since else "",
                is_current=bool(since),
                bullets=[s.strip() for s in re.findall(r"I (?:built|made|led|ran) [^.]+", summary)],
            )
            sections.append(_section("experience", "Experience", entries=[job]))
        if skills:
            groups = [ExtractedGroup(name="", skills=skills)]
            sections.append(_section("skills", "Skills", groups=groups))
        basics = ExtractedBasics(
            full_name=name[1] if name else "", headline="", email=email[0] if email else "", phone="",
            location="", links=[], unsure=[],
        )  # fmt: skip
        questions = ["Which school or university did you attend?"]
        return self._answer(ExtractedResume(basics=basics, sections=sections, questions=questions))

    def read_job(self, text: str) -> Answer[JobFacts]:
        company = re.search(r"\bat\s+([A-Z]\w+(?:\s[A-Z]\w+)*)", text)
        lines = [line.strip(" \t•-*") for line in re.split(r"[\n.;]", text)]
        requirements = []
        for line in lines:
            skills = [s for s in KNOWN_SKILLS if re.search(rf"(?<!\w){re.escape(s)}(?!\w)", line, re.IGNORECASE)]
            if skills and len(requirements) < 12:
                nice = bool(re.search(r"nice|plus|bonus|prefer", line, re.IGNORECASE))
                requirements.append(
                    JobRequirement(
                        text=line[:200], kind="nice" if nice else "must", category="skill", keywords=skills
                    )
                )
        first = next((line for line in lines if line), "")
        role = re.split(r"\s+at\s+", first)[0][:100]
        return self._answer(
            JobFacts(company=company[1] if company else "", role_title=role, requirements=requirements)
        )

    @staticmethod
    def _labelled(outline: str) -> list[tuple[str, str]]:
        return re.findall(r"^\s*\[(\w+)\]\s?(.*)$", outline, re.MULTILINE)

    @staticmethod
    def _keywords(requirement: str) -> list[str]:
        return [s for s in KNOWN_SKILLS if re.search(rf"(?<!\w){re.escape(s)}(?!\w)", requirement, re.IGNORECASE)]

    def check_coverage(self, outline: str, requirements: list[str]) -> Answer[CoverageReport]:
        items = []
        for number, requirement in enumerate(requirements, 1):
            words = self._keywords(requirement)
            found = {
                word: [ref for ref, text in self._labelled(outline) if word.lower() in text.lower()] for word in words
            }
            hits = [word for word in words if found[word]]
            status = "covered" if words and len(hits) == len(words) else "partial" if hits else "missing"
            question = f"Have you used {words[0] if words else 'this'}? If so, add where and how in the editor."
            items.append(
                CoverageDraft(
                    requirement=number,
                    status=status,
                    evidence=list(dict.fromkeys(ref for word in hits for ref in found[word]))[:3],
                    note="",
                    question=question if status == "missing" else "",
                )
            )
        return self._answer(CoverageReport(items=items))

    def suggest(self, outline: str, requirements: list[str], coverage: str) -> Answer[SuggestionList]:
        labelled = self._labelled(outline)
        bullets = [(ref, text) for ref, text in labelled if ref.startswith("b")]
        groups = [(ref, text) for ref, text in labelled if ref.startswith("g")]
        wanted = [(n, s) for n, r in enumerate(requirements, 1) for s in self._keywords(r)]
        everything = outline.lower()
        out: list[SuggestionDraft] = []

        def add(kind: str, target: str, reason: str, **values) -> None:
            base = {"after": "", "order": [], "requirements": [], "added_facts": []}
            out.append(SuggestionDraft(type=kind, target=target, reason=reason, **(base | values)))

        missing = [(n, s) for n, s in wanted if s.lower() not in everything]
        if bullets and missing:
            number, skill = missing[0]
            ref, text = bullets[min(1, len(bullets) - 1)]
            add(
                "rewrite", ref, f"Names {skill}, which the job asks for.",
                after=f"{text.rstrip('.')} with {skill}", requirements=[number],
                added_facts=[AddedFact(text=skill, kind="skill")],
            )  # fmt: skip
        if len(bullets) > 1:
            score = {ref: sum(s.lower() in text.lower() for _, s in wanted) for ref, text in bullets}
            entry = re.search(r"\[(e\d+)\][^\n]*\n((?:\s+\[b\d+\][^\n]*\n?)+)", outline)
            if entry:
                inside = re.findall(r"\[(b\d+)\]", entry[2])
                ordered = sorted(inside, key=lambda ref: -score[ref])
                if ordered != inside:
                    add("reorder", entry[1], "Puts the closest match to the job first.", order=ordered)
            unrelated = [ref for ref, _ in bullets if score[ref] == 0]
            if len(unrelated) > 1:
                add("hide", unrelated[-1], "Not related to this job.")
        listed = " ".join(text for _, text in groups).lower()
        for number, skill in wanted:
            if groups and skill.lower() in everything and skill.lower() not in listed:
                add(
                    "add_skill", groups[0][0], "Already in your experience, but missing from your skills.",
                    after=skill, requirements=[number],
                )  # fmt: skip
                break
        return self._answer(SuggestionList(suggestions=out))
