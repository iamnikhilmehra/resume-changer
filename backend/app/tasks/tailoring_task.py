"""Comparing a resume with a job and writing suggestions."""

import json
import uuid
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app import tailoring
from app.ai.base import Answer
from app.ai.schemas import JobFacts
from app.content.models import ResumeContent, one_line
from app.context import AppContext
from app.models import JobDescription, ResumeVersion, Suggestion, Tailoring
from app.tasks.import_task import asking_ai
from app.tasks.queue import Claim
from app.tasks.worker import Run, TaskFailed

MAX_REQUIREMENTS = 25


def _get(run: Run, *, lock: bool = False) -> Tailoring:
    query = select(Tailoring).where(
        Tailoring.id == uuid.UUID(run.payload["tailoring_id"]), Tailoring.user_id == run.claim.user_id
    )
    item = run.db.scalar(query.with_for_update(key_share=True) if lock else query)
    if item is None:
        raise TaskFailed("not_found", "This tailoring was deleted.")
    return item


def _requirements(facts: JobFacts) -> list[dict[str, Any]]:
    kept = [r for r in facts.requirements if r.text.strip()][:MAX_REQUIREMENTS]
    return [
        {
            "id": str(uuid.uuid4()),
            "text": one_line(r.text).strip()[:300],
            "kind": r.kind,
            "category": r.category,
            "keywords": [one_line(k).strip()[:60] for k in r.keywords if k.strip()][:10],
        }
        for r in kept
    ]


class _Cost:
    def __init__(self) -> None:
        self.model, self.input_tokens, self.output_tokens = "", 0, 0

    def add[T](self, answer: Answer[T]) -> T:
        self.model = answer.model
        self.input_tokens += answer.input_tokens
        self.output_tokens += answer.output_tokens
        return answer.value


def _read_job(run: Run, job_id: uuid.UUID, cost: _Cost) -> list[dict[str, Any]]:
    """The job's requirements. Read by the AI the first time, and kept for later tailorings."""
    job = run.db.get_one(JobDescription, job_id)
    if job.requirements:
        return job.requirements
    run.step("reading_job")
    text = job.text
    run.release()
    with asking_ai():
        read = cost.add(run.ctx.ai.read_job(text))
    requirements = _requirements(read)
    if not requirements:
        raise TaskFailed("no_requirements", "We could not find any requirements in this job description.")
    job = run.db.get_one(JobDescription, job_id, with_for_update={"key_share": True}, populate_existing=True)
    if job.requirements:
        return job.requirements  # another tailoring got there first
    job.requirements = requirements
    job.company = job.company or one_line(read.company).strip()[:200] or None
    job.role_title = job.role_title or one_line(read.role_title).strip()[:200] or None
    run.release()
    return requirements


def run_tailoring(run: Run) -> dict[str, Any]:
    item = _get(run)
    version = run.db.scalars(
        select(ResumeVersion).where(
            ResumeVersion.resume_id == item.resume_id, ResumeVersion.number == item.base_version
        )
    ).one()
    content = ResumeContent.model_validate(version.content)
    cost = _Cost()
    requirements = _read_job(run, item.job_description_id, cost)
    run.release()

    outline = tailoring.build_outline(content)
    texts = [f"({r['kind']}) {r['text']}" for r in requirements]
    run.step("matching")
    with asking_ai():
        report = cost.add(run.ctx.ai.check_coverage(outline.text, texts))
    coverage, gaps = tailoring.check_coverage(report, outline, requirements)

    run.step("writing_suggestions")
    shown = json.dumps(
        [{"requirement": n, "status": i["status"], "note": i["note"]} for n, i in enumerate(coverage["items"], 1)]
    )
    with asking_ai():
        drafts = cost.add(run.ctx.ai.suggest(outline.text, texts, shown))

    run.step("checking_facts")
    checked = tailoring.check_suggestions(drafts.suggestions, content, outline, requirements)
    item = _get(run, lock=True)
    run.db.execute(delete(Suggestion).where(Suggestion.tailoring_id == item.id))
    for position, suggestion in enumerate(checked):
        run.db.add(
            Suggestion(
                tailoring_id=item.id,
                position=position,
                type=suggestion.type,
                target=suggestion.target,
                change=suggestion.change,
                reason=suggestion.reason,
                requirement_ids=suggestion.requirement_ids,
                flags=suggestion.flags,
            )
        )
    item.coverage, item.gaps, item.status = coverage, gaps, "ready"
    item.ai_usage = {
        "model": cost.model,
        "input_tokens": cost.input_tokens,
        "output_tokens": cost.output_tokens,
    }
    return {"kind": "tailoring", "tailoring_id": str(item.id)}


def tailoring_failed(db: Session, _: AppContext, claimed: Claim, error: dict[str, Any]) -> None:
    db.execute(
        update(Tailoring)
        .where(Tailoring.id == uuid.UUID(claimed.payload["tailoring_id"]))
        .values(status="failed", error=error)
    )
