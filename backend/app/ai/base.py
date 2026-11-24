"""The one way the app talks to an AI. Swap the model or provider behind it."""

from dataclasses import dataclass
from typing import Protocol

from app.ai.schemas import CoverageReport, ExtractedResume, JobFacts, SuggestionList


class AIUnavailable(Exception):
    """The service is down, busy, or unreachable. Trying later may work."""


class AIRefused(Exception):
    """The service declined, or its answer could not be used. Trying again is unlikely to help."""


@dataclass(frozen=True)
class Answer[T]:
    value: T
    model: str
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass(frozen=True)
class ResumeSource:
    """A resume to read. `text` has one line per paragraph. `pdf` is set for PDF uploads."""

    text: str
    pdf: bytes | None = None


class AI(Protocol):
    def read_resume(self, source: ResumeSource) -> Answer[ExtractedResume]: ...

    def read_summary(self, summary: str) -> Answer[ExtractedResume]: ...

    def read_job(self, text: str) -> Answer[JobFacts]: ...

    def check_coverage(self, outline: str, requirements: list[str]) -> Answer[CoverageReport]: ...

    def suggest(self, outline: str, requirements: list[str], coverage: str) -> Answer[SuggestionList]: ...
