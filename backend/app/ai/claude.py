"""The AI behind the app, using Claude."""

import base64
import logging
from typing import Any

import anthropic
from pydantic import BaseModel, ValidationError

from app.ai import prompts
from app.ai.base import AIRefused, AIUnavailable, Answer, ResumeSource
from app.ai.schemas import CoverageReport, ExtractedResume, JobFacts, SuggestionList

log = logging.getLogger(__name__)
MAX_TOKENS = 16_000


def _tagged(tag: str, text: str) -> dict[str, str]:
    """User text inside a tag it cannot close by itself."""
    return {"type": "text", "text": f"<{tag}>\n{text.replace('</', '< /')}\n</{tag}>"}


def _numbered(items: list[str]) -> str:
    return "\n".join(f"{number}. {item}" for number, item in enumerate(items, 1))


class ClaudeAI:
    def __init__(self, model: str, api_key: str | None, *, base_url: str | None = None, max_retries: int = 2):
        # Without a key, the SDK looks for credentials in the environment.
        self._client = anthropic.Anthropic(api_key=api_key, base_url=base_url, timeout=180, max_retries=max_retries)
        self._model = model

    def _ask[T: BaseModel](
        self, system: str, content: list[dict[str, Any]], shape: type[T], effort: str
    ) -> Answer[T]:
        try:
            response = self._client.beta.messages.parse(
                model=self._model,
                max_tokens=MAX_TOKENS,
                system=system,
                messages=[{"role": "user", "content": content}],
                output_format=shape,
                output_config={"effort": effort},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except (anthropic.APIConnectionError, anthropic.RateLimitError) as error:
            raise AIUnavailable(type(error).__name__) from error
        except anthropic.APIStatusError as error:
            log.warning("AI request failed: status %s, request %s", error.status_code, error.request_id)
            if error.status_code >= 500:
                raise AIUnavailable(f"status {error.status_code}") from error
            if error.status_code == 413:
                raise AIRefused("The text is too long") from error
            raise RuntimeError(f"The AI service rejected our request ({error.status_code})") from error
        except ValidationError as error:
            raise AIRefused("The answer did not have the expected shape") from error
        if response.stop_reason != "end_turn" or response.parsed_output is None:
            log.warning("AI answer not usable: %s", response.stop_reason)
            raise AIRefused(f"Stopped early: {response.stop_reason}")
        usage = response.usage
        return Answer(response.parsed_output, response.model, usage.input_tokens, usage.output_tokens)

    def read_resume(self, source: ResumeSource) -> Answer[ExtractedResume]:
        if source.pdf is None:
            content = [_tagged("resume", source.text)]
        else:
            data = base64.standard_b64encode(source.pdf).decode()
            content = [
                {
                    "type": "document",
                    "source": {"type": "base64", "media_type": "application/pdf", "data": data},
                },
                {"type": "text", "text": "The document is the resume to read."},
            ]
        return self._ask(prompts.READ_RESUME, content, ExtractedResume, "medium")

    def read_summary(self, summary: str) -> Answer[ExtractedResume]:
        return self._ask(prompts.READ_SUMMARY, [_tagged("description", summary)], ExtractedResume, "medium")

    def read_job(self, text: str) -> Answer[JobFacts]:
        return self._ask(prompts.READ_JOB, [_tagged("job", text)], JobFacts, "low")

    def check_coverage(self, outline: str, requirements: list[str]) -> Answer[CoverageReport]:
        content = [_tagged("resume", outline), _tagged("requirements", _numbered(requirements))]
        return self._ask(prompts.CHECK_COVERAGE, content, CoverageReport, "medium")

    def suggest(self, outline: str, requirements: list[str], coverage: str) -> Answer[SuggestionList]:
        content = [
            _tagged("resume", outline),
            _tagged("requirements", _numbered(requirements)),
            _tagged("coverage", coverage),
        ]
        return self._ask(prompts.SUGGEST, content, SuggestionList, "high")
