"""What we ask the AI to return.

Every field is required and nothing is null: an empty string means "not there". That keeps the schemas inside
the limits of structured output, and gives the model no reason to fill a gap.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ExtractedLink(Strict):
    label: str
    url: str


class ExtractedBasics(Strict):
    full_name: str
    headline: str
    email: str
    phone: str
    location: str
    links: list[ExtractedLink]
    unsure: list[str]


class ExtractedEntry(Strict):
    title: str
    organization: str
    location: str
    start_date: str
    end_date: str
    is_current: bool
    date_text: str
    url: str
    note: str
    bullets: list[str]
    unsure: list[str]


class ExtractedGroup(Strict):
    name: str
    skills: list[str]


class ExtractedSection(Strict):
    type: Literal[
        "summary",
        "experience",
        "education",
        "projects",
        "certifications",
        "awards",
        "publications",
        "volunteering",
        "custom",
        "skills",
        "languages",
    ]
    title: str
    text: str
    entries: list[ExtractedEntry]
    groups: list[ExtractedGroup]


class ExtractedResume(Strict):
    basics: ExtractedBasics
    sections: list[ExtractedSection]
    questions: list[str]


class JobRequirement(Strict):
    text: str
    kind: Literal["must", "nice"]
    category: Literal["skill", "experience", "education", "other"]
    keywords: list[str]


class JobFacts(Strict):
    company: str
    role_title: str
    requirements: list[JobRequirement]


class CoverageDraft(Strict):
    requirement: int
    status: Literal["covered", "partial", "missing"]
    evidence: list[str]
    note: str
    question: str


class CoverageReport(Strict):
    items: list[CoverageDraft]


class AddedFact(Strict):
    text: str
    kind: Literal["number", "skill", "organization", "claim"]


class SuggestionDraft(Strict):
    type: Literal["rewrite", "reorder", "hide", "add_skill"]
    target: str
    after: str
    order: list[str]
    reason: str
    requirements: list[int]
    added_facts: list[AddedFact]


class SuggestionList(Strict):
    suggestions: list[SuggestionDraft]
