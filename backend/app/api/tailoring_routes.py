import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter
from pydantic import Field, model_validator
from sqlalchemy import select, update
from sqlalchemy.orm import Session, defer

from app import accounts, resumes, tailoring
from app.api.common import Body, Ctx, CurrentUser, Db, Out, Page, Paging, Title, paginate
from app.api.import_routes import IdempotencyHeader
from app.api.job_routes import find_job
from app.api.resume_routes import ResumeResponse, answer
from app.api.task_routes import ErrorOut, TaskOut, task_out
from app.content.models import Target, many_lines, one_line
from app.errors import invalid, not_found, wrong_state
from app.idempotency import once
from app.models import JobDescription, Resume, Suggestion, Tailoring, Task, User
from app.tasks import queue

router = APIRouter(tags=["Tailoring"])

Decision = Literal["pending", "accepted", "edited", "rejected"]


class SuggestionFlag(Out):
    code: Literal["new_number", "new_skill", "new_organization", "new_claim"]
    text: str
    message: str


class SuggestionBase(Out):
    id: uuid.UUID
    target: Target
    reason: str
    requirement_ids: list[uuid.UUID]
    flags: list[SuggestionFlag]
    decision: Decision
    edited_text: str | None


class RewriteSuggestion(SuggestionBase):
    type: Literal["rewrite"]
    before: str
    after: str


class ReorderSuggestion(SuggestionBase):
    type: Literal["reorder"]
    before: list[uuid.UUID]
    after: list[uuid.UUID]


class HideSuggestion(SuggestionBase):
    type: Literal["hide"]


class AddSkillSuggestion(SuggestionBase):
    type: Literal["add_skill"]
    after: str


SuggestionOut = Annotated[
    RewriteSuggestion | ReorderSuggestion | HideSuggestion | AddSkillSuggestion, Field(discriminator="type")
]


class CoverageItem(Out):
    requirement_id: uuid.UUID
    status: Literal["covered", "partial", "missing"]
    evidence: list[Target]
    note: str | None


class Coverage(Out):
    covered: int
    total: int
    items: list[CoverageItem]


class Gap(Out):
    requirement_id: uuid.UUID
    question: str


class TailoringOut(Out):
    id: uuid.UUID
    resume_id: uuid.UUID
    base_version: int
    job_description_id: uuid.UUID
    status: Literal["processing", "ready", "applied", "discarded", "failed"]
    task_id: uuid.UUID
    coverage: Coverage | None
    suggestions: list[SuggestionOut]
    gaps: list[Gap]
    result_resume_id: uuid.UUID | None
    error: ErrorOut | None
    created_at: datetime


class TailoringResponse(Out):
    tailoring: TailoringOut


class TailoringStarted(Out):
    tailoring_id: uuid.UUID
    task: TaskOut


class SuggestionResponse(Out):
    suggestion: SuggestionOut


class StartBody(Body):
    job_description_id: uuid.UUID


class DecisionBody(Body):
    decision: Decision
    edited_text: Annotated[str, Field(max_length=1500)] | None = None

    @model_validator(mode="after")
    def _text_only_when_edited(self):
        if self.decision == "edited" and not (self.edited_text or "").strip():
            raise ValueError("Write the text you want to use.")
        if self.decision != "edited" and self.edited_text is not None:
            raise ValueError("Send edited_text only when the decision is 'edited'.")
        return self


class ApplyBody(Body):
    title: Title


_SHAPES = {
    "rewrite": RewriteSuggestion,
    "reorder": ReorderSuggestion,
    "hide": HideSuggestion,
    "add_skill": AddSkillSuggestion,
}


def suggestion_out(item: Suggestion) -> SuggestionOut:
    return _SHAPES[item.type](
        id=item.id,
        type=item.type,
        target=item.target,
        reason=item.reason,
        requirement_ids=item.requirement_ids,
        flags=item.flags,
        decision=item.decision,
        edited_text=item.edited_text,
        **item.change,
    )


def suggestions_of(db: Session, item: Tailoring) -> list[Suggestion]:
    return list(
        db.scalars(select(Suggestion).where(Suggestion.tailoring_id == item.id).order_by(Suggestion.position))
    )


def tailoring_out(item: Tailoring, suggestions: list[Suggestion]) -> TailoringOut:
    return TailoringOut(
        id=item.id,
        resume_id=item.resume_id,
        base_version=item.base_version,
        job_description_id=item.job_description_id,
        status=item.status,
        task_id=item.task_id,
        coverage=item.coverage,
        suggestions=[suggestion_out(s) for s in suggestions],
        gaps=item.gaps or [],
        result_resume_id=item.result_resume_id,
        error=item.error,
        created_at=item.created_at,
    )


def get_owned(db: Session, user: User, tailoring_id: uuid.UUID, *, lock: bool = False) -> Tailoring:
    query = select(Tailoring).where(Tailoring.id == tailoring_id, Tailoring.user_id == user.id)
    item = db.scalar(query.with_for_update(key_share=True) if lock else query)
    if item is None:
        raise not_found("This tailoring")
    return item


def get_ready(db: Session, user: User, tailoring_id: uuid.UUID) -> Tailoring:
    """Locked, so a decision cannot slip in while the suggestions are being applied."""
    item = get_owned(db, user, tailoring_id, lock=True)
    if item.status != "ready":
        raise wrong_state("These suggestions can no longer be changed.")
    return item


# --- starting


@router.post("/resumes/{resume_id}/tailorings", status_code=202)
def start_tailoring(
    resume_id: uuid.UUID, body: StartBody, user: CurrentUser, ctx: Ctx, db: Db, key: IdempotencyHeader = None
) -> TailoringStarted:
    resume = resumes.get_owned(db, user, resume_id, lock=True)
    job = find_job(db, user, body.job_description_id)
    if job is None:
        raise invalid("job_description_id", "Choose one of your job descriptions.")

    def create() -> dict[str, str]:
        resumes.save_if_changed(db, resume, "Before tailoring")
        tailoring_id = uuid.uuid4()
        task = queue.enqueue(db, user.id, "tailoring", {"tailoring_id": str(tailoring_id)})
        accounts.spend_usage(db, user, "tailoring", ctx.settings.monthly_tailorings, task.id)
        db.add(
            Tailoring(
                id=tailoring_id,
                user_id=user.id,
                resume_id=resume.id,
                base_version=resume.latest_version,
                job_description_id=job.id,
                task_id=task.id,
            )
        )
        db.flush()
        return {"tailoring_id": str(tailoring_id), "task_id": str(task.id)}

    made = once(db, user.id, "tailorings", key, f"{resume.id} {job.id}".encode(), create)
    db.commit()
    task = db.get_one(Task, uuid.UUID(made["task_id"]))
    db.refresh(task)
    return TailoringStarted(tailoring_id=uuid.UUID(made["tailoring_id"]), task=task_out(task))


# --- looking


@router.get("/resumes/{resume_id}/tailorings")
def list_tailorings(resume_id: uuid.UUID, user: CurrentUser, db: Db, page: Paging) -> Page[TailoringOut]:
    resume = resumes.get_owned(db, user, resume_id)
    query = select(Tailoring).where(Tailoring.resume_id == resume.id).options(defer(Tailoring.ai_usage))
    return paginate(db, query, page, Tailoring.created_at, Tailoring.id, lambda t: tailoring_out(t, []))


@router.get("/tailorings/{tailoring_id}")
def get_tailoring(tailoring_id: uuid.UUID, user: CurrentUser, db: Db) -> TailoringResponse:
    item = get_owned(db, user, tailoring_id)
    return TailoringResponse(tailoring=tailoring_out(item, suggestions_of(db, item)))


# --- deciding


def _text_limit(item: Suggestion) -> int:
    if item.type == "add_skill":
        return 100
    target = Target.model_validate(item.target)
    if target.section_id is None:
        return tailoring.LIMITS["headline"]
    return tailoring.LIMITS["bullet" if target.bullet_id else "summary"]


@router.patch("/tailorings/{tailoring_id}/suggestions/{suggestion_id}")
def decide_suggestion(
    tailoring_id: uuid.UUID, suggestion_id: uuid.UUID, body: DecisionBody, user: CurrentUser, db: Db
) -> SuggestionResponse:
    item = get_ready(db, user, tailoring_id)
    suggestion = db.scalar(
        select(Suggestion).where(Suggestion.id == suggestion_id, Suggestion.tailoring_id == item.id)
    )
    if suggestion is None:
        raise not_found("This suggestion")
    text = None
    if body.decision == "edited":
        if suggestion.type not in ("rewrite", "add_skill"):
            raise invalid("decision", "Only text suggestions can be edited.")
        is_summary = suggestion.type == "rewrite" and _text_limit(suggestion) == tailoring.LIMITS["summary"]
        text = (many_lines if is_summary else one_line)(body.edited_text).strip()
        if len(text) > _text_limit(suggestion):
            raise invalid("edited_text", f"Use at most {_text_limit(suggestion)} characters.")
    suggestion.decision, suggestion.edited_text = body.decision, text
    db.commit()
    return SuggestionResponse(suggestion=suggestion_out(suggestion))


@router.post("/tailorings/{tailoring_id}/accept-unflagged")
def accept_unflagged(tailoring_id: uuid.UUID, user: CurrentUser, db: Db) -> TailoringResponse:
    item = get_ready(db, user, tailoring_id)
    db.execute(
        update(Suggestion)
        .where(Suggestion.tailoring_id == item.id, Suggestion.decision == "pending", Suggestion.flags == [])
        .values(decision="accepted")
    )
    db.commit()
    return TailoringResponse(tailoring=tailoring_out(item, suggestions_of(db, item)))


@router.post("/tailorings/{tailoring_id}/apply", status_code=201)
def apply_tailoring(tailoring_id: uuid.UUID, body: ApplyBody, user: CurrentUser, db: Db) -> ResumeResponse:
    item = get_ready(db, user, tailoring_id)
    base = db.get_one(Resume, item.resume_id)
    version = resumes.get_version(db, base, item.base_version)
    accepted = [
        tailoring.Accepted(s.type, Target.model_validate(s.target), s.change, s.edited_text)
        for s in suggestions_of(db, item)
        if s.decision in ("accepted", "edited")
    ]
    made = resumes.create(
        db,
        user.id,
        body.title,
        tailoring.apply_suggestions(version.content, accepted),
        render_mode=version.render_mode,
        template_id=version.template_id,
        origin="tailoring",
        kind="tailored",
        base=base,
        job=db.get_one(JobDescription, item.job_description_id),
        source=resumes.source_of(base),
    )
    item.status, item.result_resume_id = "applied", made.id
    return answer(db, made)


@router.post("/tailorings/{tailoring_id}/discard", status_code=204)
def discard_tailoring(tailoring_id: uuid.UUID, user: CurrentUser, db: Db) -> None:
    item = get_ready(db, user, tailoring_id)
    item.status = "discarded"
    db.commit()
