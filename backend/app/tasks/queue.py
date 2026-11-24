"""The list of background work, kept in the tasks table.

A worker takes a task by locking its row, so two workers never take the same one. While it works it keeps a
heartbeat. If the heartbeat stops, another worker may take the task; the attempt number then changes, and
results written with the old number are ignored.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import case, func, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.errors import rate_limited
from app.models import Task

QUICK = ("preview", "export")
MAX_ATTEMPTS = 3
MAX_UNFINISHED = 20  # per person
STALE_AFTER = timedelta(seconds=90)
Sessions = sessionmaker[Session]


@dataclass(frozen=True)
class Claim:
    task_id: uuid.UUID
    user_id: uuid.UUID
    kind: str
    payload: dict[str, Any]
    attempt: int


def enqueue(db: Session, user_id: uuid.UUID, kind: str, payload: dict[str, Any]) -> Task:
    unfinished = select(func.count()).where(Task.user_id == user_id, Task.status.in_(("queued", "running")))
    if (db.scalar(unfinished) or 0) >= MAX_UNFINISHED:
        raise rate_limited(10)
    return _add(db, user_id, kind, payload)


def _add(db: Session, user_id: uuid.UUID, kind: str, payload: dict[str, Any]) -> Task:
    task = Task(id=uuid.uuid4(), user_id=user_id, kind=kind, payload=payload)
    db.add(task)
    db.flush()
    return task


def already_done(db: Session, user_id: uuid.UUID, kind: str, result: dict[str, Any]) -> Task:
    """A task for work that turned out to be finished already."""
    task = _add(db, user_id, kind, {})
    task.status, task.result, task.finished_at = "succeeded", result, datetime.now(UTC)
    return task


def _claim(task: Task) -> Claim:
    return Claim(task.id, task.user_id, task.kind, dict(task.payload), task.attempts)


def claim(sessions: Sessions, kinds: tuple[str, ...] | None = None) -> Claim | None:
    with sessions.begin() as db:
        query = select(Task).where(Task.status == "queued", Task.run_after <= func.now())
        if kinds:
            query = query.where(Task.kind.in_(kinds))
        quick_first = case((Task.kind.in_(QUICK), 0), else_=1)
        task = db.scalar(query.order_by(quick_first, Task.run_after).limit(1).with_for_update(skip_locked=True))
        if task is None:
            return None
        task.status, task.attempts = "running", task.attempts + 1
        task.heartbeat_at = datetime.now(UTC)
        return _claim(task)


def _mine(claimed: Claim):
    return update(Task).where(Task.id == claimed.task_id, Task.status == "running", Task.attempts == claimed.attempt)


def heartbeat(sessions: Sessions, claimed: Claim, step: str | None = None) -> None:
    values: dict[str, Any] = {"heartbeat_at": func.now()}
    if step:
        values["step"] = step
    with sessions.begin() as db:
        db.execute(_mine(claimed).values(**values))


def mark_succeeded(db: Session, claimed: Claim, result: dict[str, Any]) -> bool:
    done = db.execute(
        _mine(claimed)
        .values(status="succeeded", result=result, finished_at=func.now())
        .returning(Task.id)
        .execution_options(synchronize_session=False)
    )
    return done.first() is not None


def mark_failed(db: Session, claimed: Claim, error: dict[str, Any]) -> bool:
    done = db.execute(
        _mine(claimed)
        .values(status="failed", error=error, finished_at=func.now())
        .returning(Task.id)
        .execution_options(synchronize_session=False)
    )
    return done.first() is not None


def try_again_later(sessions: Sessions, claimed: Claim) -> None:
    wait = timedelta(seconds=5 * 4 ** (claimed.attempt - 1))
    with sessions.begin() as db:
        db.execute(_mine(claimed).values(status="queued", run_after=func.now() + wait, heartbeat_at=None))


def requeue_stale(sessions: Sessions) -> list[Claim]:
    """Give back work whose worker has gone quiet. Returns the work that has been tried too often."""
    too_often: list[Claim] = []
    with sessions.begin() as db:
        gone_quiet = select(Task).where(Task.status == "running", Task.heartbeat_at < datetime.now(UTC) - STALE_AFTER)
        for task in db.scalars(gone_quiet.with_for_update(skip_locked=True)):
            if task.attempts >= MAX_ATTEMPTS:
                too_often.append(_claim(task))
            else:
                task.status, task.run_after, task.heartbeat_at = "queued", datetime.now(UTC), None
    return too_often
