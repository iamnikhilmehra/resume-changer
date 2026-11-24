"""The shape of a resume. Matches "Resume data" in docs/project-guide.md."""

import hashlib
import json
import re
import uuid
from collections.abc import Iterator
from typing import Annotated, Any, Literal, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from app.content.inline import is_allowed_link

_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f  ￾￿]")
_CONTROL_KEEP_LINES = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f￾￿]")


def one_line(value: str) -> str:
    """Control characters cannot be stored or printed, and line breaks do not belong in these fields."""
    return _CONTROL.sub(" ", value)


def many_lines(value: str) -> str:
    return _CONTROL_KEEP_LINES.sub(" ", value.replace("\r\n", "\n").replace("\r", "\n"))


def _link(value: str) -> str:
    if not is_allowed_link(value):
        raise ValueError("Links must start with https://, http:// or mailto:")
    return value


def line(limit: int) -> Any:
    return Annotated[str, Field(max_length=limit), AfterValidator(one_line)]


Short = line(200)
Long = line(600)
Link = Annotated[str, Field(max_length=1000), AfterValidator(_link)]
PartialDate = Annotated[str, Field(pattern=r"^\d{4}(-(0[1-9]|1[0-2]))?$")]
Summary = Annotated[str, Field(max_length=1500), AfterValidator(many_lines)]


class Part(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_serialization_defaults_required=True)


class ProfileLink(Part):
    id: uuid.UUID
    label: Short
    url: Link


class Basics(Part):
    full_name: Short | None = None
    headline: Short | None = None
    email: Short | None = None
    phone: Short | None = None
    location: Short | None = None
    links: Annotated[list[ProfileLink], Field(max_length=10)] = []


class Bullet(Part):
    id: uuid.UUID
    text: Long
    hidden: bool


class Entry(Part):
    id: uuid.UUID
    hidden: bool
    title: Short | None
    organization: Short | None
    location: Short | None
    start_date: PartialDate | None
    end_date: PartialDate | None
    is_current: bool
    date_text: Short | None
    url: Link | None
    note: Long | None
    bullets: Annotated[list[Bullet], Field(max_length=20)]

    @model_validator(mode="after")
    def _no_end_while_current(self) -> Self:
        if self.is_current and self.end_date:
            raise ValueError("end_date must be empty when is_current is true")
        return self


class SkillGroup(Part):
    id: uuid.UUID
    name: Short | None
    skills: Annotated[list[line(100)], Field(max_length=50)]
    hidden: bool


class _Section(Part):
    id: uuid.UUID
    title: Short
    hidden: bool


class TextSection(_Section):
    type: Literal["summary"]
    text: Summary


ENTRY_TYPES = (
    "experience",
    "education",
    "projects",
    "certifications",
    "awards",
    "publications",
    "volunteering",
    "custom",
)


class EntrySection(_Section):
    type: Literal[
        "experience",
        "education",
        "projects",
        "certifications",
        "awards",
        "publications",
        "volunteering",
        "custom",
    ]
    entries: Annotated[list[Entry], Field(max_length=30)]


class SkillSection(_Section):
    type: Literal["skills", "languages"]
    groups: Annotated[list[SkillGroup], Field(max_length=20)]


Section = Annotated[TextSection | EntrySection | SkillSection, Field(discriminator="type")]


class ResumeContent(Part):
    schema_version: Literal[1] = 1
    basics: Basics
    sections: Annotated[list[Section], Field(max_length=20)]

    def ids(self) -> Iterator[uuid.UUID]:
        yield from (link.id for link in self.basics.links)
        for section in self.sections:
            yield section.id
            for entry in getattr(section, "entries", []):
                yield entry.id
                yield from (b.id for b in entry.bullets)
            yield from (g.id for g in getattr(section, "groups", []))

    @model_validator(mode="after")
    def _ids_are_unique(self) -> Self:
        seen: set[uuid.UUID] = set()
        for identifier in self.ids():
            if identifier in seen:
                raise ValueError(f"The id {identifier} is used more than once")
            seen.add(identifier)
        return self

    def to_json(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


class Target(Part):
    """Points at one place in the content. section_id is null for basics."""

    section_id: uuid.UUID | None = None
    entry_id: uuid.UUID | None = None
    bullet_id: uuid.UUID | None = None
    group_id: uuid.UUID | None = None
    field: str | None = None


def blank() -> ResumeContent:
    return ResumeContent(
        basics=Basics(),
        sections=[
            TextSection(id=uuid.uuid4(), type="summary", title="Summary", hidden=False, text=""),
            EntrySection(id=uuid.uuid4(), type="experience", title="Experience", hidden=False, entries=[]),
            EntrySection(id=uuid.uuid4(), type="education", title="Education", hidden=False, entries=[]),
            SkillSection(id=uuid.uuid4(), type="skills", title="Skills", hidden=False, groups=[]),
        ],
    )


def fingerprint(content: dict[str, Any], render_mode: str, template_id: uuid.UUID | None) -> str:
    """The same content and design always give the same value."""
    text = json.dumps([content, render_mode, str(template_id)], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()
