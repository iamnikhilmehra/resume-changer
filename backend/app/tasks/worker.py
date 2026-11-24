"""Does the background work. Run with: python -m app.tasks.worker"""

import contextlib
import logging
import signal
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import batched
from typing import Any

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.accounts import refund_usage
from app.config import Settings
from app.context import AppContext, build_context
from app.models import (
    EmailToken,
    File,
    IdempotencyKey,
    Import,
    LoginSession,
    RateLimit,
    Render,
    Resume,
    Task,
)
from app.tasks import queue
from app.tasks.queue import Claim

log = logging.getLogger(__name__)
# Failures that are not the user's doing. Deleting something while it is worked on is not among them.
REFUNDED = {"server_error", "ai_unavailable", "file_unreadable", "unsupported_file"}
OUR_FAULT = "Something went wrong on our side. Please try again."


class TaskFailed(Exception):
    """The work cannot succeed. The message is safe to show to the user."""

    def __init__(self, code: str, message: str):
        super().__init__(code)
        self.code, self.message = code, message


class TryAgain(TaskFailed):
    """The work may succeed later. If it never does, the user sees this code and message."""


@dataclass
class Run:
    """What a handler gets to work with."""

    ctx: AppContext
    db: Session
    claim: Claim

    @property
    def payload(self) -> dict[str, Any]:
        return self.claim.payload

    def step(self, name: str) -> None:
        queue.heartbeat(self.ctx.sessions, self.claim, name)

    def release(self) -> None:
        """Give the database connection back before slow work such as an AI call."""
        self.db.commit()


Handler = Callable[[Run], dict[str, Any]]
OnFailed = Callable[[Session, AppContext, Claim, dict[str, Any]], None]


def _handlers() -> dict[str, tuple[Handler, OnFailed | None]]:
    from app.tasks import handlers  # imported late: the handlers import this module

    return handlers.HANDLERS


class Worker:
    def __init__(self, ctx: AppContext):
        self._ctx = ctx
        self._active: dict[uuid.UUID, Claim] = {}
        self._stopping = threading.Event()
        self._threads: list[threading.Thread] = []

    # --- one task

    def run_once(self, kinds: tuple[str, ...] | None = None) -> bool:
        claimed = queue.claim(self._ctx.sessions, kinds)
        if claimed is None:
            return False
        self._active[claimed.task_id] = claimed
        try:
            self._run(claimed)
        finally:
            self._active.pop(claimed.task_id, None)
        return True

    def run_all(self) -> None:
        while self.run_once():
            pass

    def _run(self, claimed: Claim) -> None:
        handler, _ = _handlers()[claimed.kind]
        try:
            with self._ctx.sessions() as db:
                result = handler(Run(self._ctx, db, claimed))
                # The result and everything the handler wrote are saved together, or not at all.
                if queue.mark_succeeded(db, claimed, result):
                    db.commit()
                else:
                    log.warning("Task %s was taken over by another worker", claimed.task_id)
        except TryAgain as problem:
            self._retry_or_fail(claimed, problem)
        except TaskFailed as problem:
            self._fail(claimed, problem)
        except Exception:
            log.exception("Task %s (%s) failed", claimed.task_id, claimed.kind)
            self._retry_or_fail(claimed, TaskFailed("server_error", OUR_FAULT))

    def _retry_or_fail(self, claimed: Claim, problem: TaskFailed) -> None:
        if claimed.attempt < queue.MAX_ATTEMPTS:
            queue.try_again_later(self._ctx.sessions, claimed)
        else:
            self._fail(claimed, problem)

    def _fail(self, claimed: Claim, problem: TaskFailed) -> None:
        error = {"code": problem.code, "message": problem.message, "request_id": claimed.task_id.hex}
        _, on_failed = _handlers()[claimed.kind]
        with self._ctx.sessions() as db:
            if not queue.mark_failed(db, claimed, error):
                return
            if problem.code in REFUNDED:
                refund_usage(db, claimed.task_id)
            if on_failed:
                on_failed(db, self._ctx, claimed, error)
            db.commit()

    def recover_stale(self) -> None:
        """Deal with work whose worker died. Work that was tried too often is given up."""
        for claimed in queue.requeue_stale(self._ctx.sessions):
            log.error("Task %s (%s) kept stopping its worker", claimed.task_id, claimed.kind)
            self._fail(claimed, TaskFailed("server_error", OUR_FAULT))

    # --- keeping going

    def start(self) -> None:
        # One thread only makes previews and downloads, so they never wait behind a long AI call.
        lanes = [queue.QUICK] + [None] * max(1, self._ctx.settings.worker_threads - 1)
        loops = [lambda kinds=kinds: self._work_loop(kinds) for kinds in lanes] + [self._care_loop]
        for number, loop in enumerate(loops):
            thread = threading.Thread(target=loop, name=f"worker-{number}", daemon=True)
            thread.start()
            self._threads.append(thread)

    def stop(self, timeout: float = 30) -> None:
        self._stopping.set()
        for thread in self._threads:
            thread.join(timeout)

    def _work_loop(self, kinds: tuple[str, ...] | None) -> None:
        while not self._stopping.is_set():
            try:
                worked = self.run_once(kinds)
            except Exception:
                log.exception("Worker could not reach the database")
                worked = False
                self._stopping.wait(5)
            if not worked:
                self._stopping.wait(0.5)

    def _care_loop(self) -> None:
        next_clean_up = datetime.now(UTC)
        while not self._stopping.wait(15):
            try:
                for claimed in list(self._active.values()):
                    queue.heartbeat(self._ctx.sessions, claimed)
                self.recover_stale()
                if datetime.now(UTC) >= next_clean_up:
                    next_clean_up = datetime.now(UTC) + timedelta(hours=1)
                    self.clean_up()
            except Exception:
                log.exception("Worker upkeep failed")

    # --- upkeep

    def clean_up(self) -> None:
        """Remove what is no longer needed. Files go last, once nothing points at them."""
        now = datetime.now(UTC)
        with self._ctx.sessions.begin() as db:
            db.execute(delete(Render).where(Render.created_at < now - timedelta(days=7)))
            db.execute(delete(LoginSession).where(LoginSession.expires_at < now))
            db.execute(delete(EmailToken).where(EmailToken.expires_at < now - timedelta(days=1)))
            db.execute(delete(RateLimit).where(RateLimit.window_start < now - timedelta(days=1)))
            db.execute(delete(IdempotencyKey).where(IdempotencyKey.created_at < now - timedelta(days=2)))
            db.execute(delete(Task).where(Task.kind.in_(queue.QUICK), Task.created_at < now - timedelta(days=7)))
            db.execute(
                delete(Import).where(
                    or_(Import.status == "confirmed", Import.status == "failed"),
                    Import.created_at < now - timedelta(days=30),
                )
            )
            in_use = [
                select(column).where(column.is_not(None))
                for column in (
                    Render.file_id,
                    Resume.source_file_id,
                    Resume.thumbnail_file_id,
                    Import.file_id,
                    Import.docx_file_id,
                    Import.preview_file_id,
                )
            ]
            unused = select(File).where(
                File.created_at < now - timedelta(days=1), *[File.id.not_in(query) for query in in_use]
            )
            gone = list(db.scalars(unused))
            for file in gone:
                db.delete(file)
        for file in gone:
            self._ctx.storage.delete(file.storage_key)
        self._remove_unknown_files(now - timedelta(days=1))

    def _remove_unknown_files(self, before: datetime) -> None:
        """Stored files without a database row, left by work that was interrupted."""
        for keys in batched(self._ctx.storage.keys_older_than(before), 500):
            with self._ctx.sessions() as db:
                known = set(db.scalars(select(File.storage_key).where(File.storage_key.in_(keys))))
            for key in set(keys) - known:
                self._ctx.storage.delete(key)


def main() -> None:
    settings = Settings()
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    ctx = build_context(settings)
    ctx.prepare()
    worker = Worker(ctx)
    stopped = threading.Event()
    for name in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(ValueError):
            signal.signal(name, lambda *_: stopped.set())
    worker.start()
    log.info("Worker started")
    while not stopped.wait(1):
        pass
    worker.stop()
    ctx.close()


if __name__ == "__main__":
    main()
