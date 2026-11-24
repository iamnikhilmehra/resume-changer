"""Database tables."""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
    MetaData,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

Json = dict[str, Any]


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {  # noqa: RUF012
        str: Text,
        datetime: DateTime(timezone=True),
        uuid.UUID: Uuid,
        dict[str, Any]: JSONB(none_as_null=True),
        list[Any]: JSONB(none_as_null=True),
    }


def new_id() -> Mapped[uuid.UUID]:
    return mapped_column(primary_key=True, default=uuid.uuid4)


def created() -> Mapped[datetime]:
    return mapped_column(server_default=func.now())


def updated() -> Mapped[datetime]:
    return mapped_column(server_default=func.now(), onupdate=func.now())


def owner() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)


def one_of(column: str, *values: str) -> CheckConstraint:
    allowed = ", ".join(f"'{v}'" for v in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=column)


# --- accounts


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("email = lower(email)", name="email_lower"),)

    id: Mapped[uuid.UUID] = new_id()
    email: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str]
    password_hash: Mapped[str | None]
    google_sub: Mapped[str | None] = mapped_column(unique=True)
    email_verified_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()


class LoginSession(Base):
    __tablename__ = "sessions"

    id: Mapped[uuid.UUID] = new_id()
    user_id: Mapped[uuid.UUID] = owner()
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    created_at: Mapped[datetime] = created()
    expires_at: Mapped[datetime]


class EmailToken(Base):
    __tablename__ = "email_tokens"
    __table_args__ = (one_of("purpose", "verify", "reset"),)

    id: Mapped[uuid.UUID] = new_id()
    user_id: Mapped[uuid.UUID] = owner()
    purpose: Mapped[str]
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    created_at: Mapped[datetime] = created()
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]
    # For "verify": what this sign-up asked for. It reaches the account only when this link is confirmed.
    name: Mapped[str | None]
    password_hash: Mapped[str | None]


class RateLimit(Base):
    __tablename__ = "rate_limits"

    key: Mapped[str] = mapped_column(primary_key=True)
    window_start: Mapped[datetime] = mapped_column(primary_key=True)
    count: Mapped[int]


class UsageEvent(Base):
    """One use of a monthly allowance. Refunded when the work fails."""

    __tablename__ = "usage_events"
    __table_args__ = (
        one_of("kind", "tailoring", "import"),
        Index(None, "user_id", "kind", "created_at"),
    )

    id: Mapped[uuid.UUID] = new_id()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str]
    task_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tasks.id", ondelete="SET NULL"), index=True)
    created_at: Mapped[datetime] = created()
    refunded_at: Mapped[datetime | None]


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    endpoint: Mapped[str] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(primary_key=True)
    request_hash: Mapped[str]
    response: Mapped[Json | None]
    created_at: Mapped[datetime] = created()


# --- background work and files


class Task(Base):
    __tablename__ = "tasks"
    __table_args__ = (
        one_of("kind", "import", "tailoring", "preview", "export"),
        one_of("status", "queued", "running", "succeeded", "failed"),
        Index("ix_tasks_waiting", "run_after", postgresql_where=text("status = 'queued'")),
        Index("ix_tasks_running", "heartbeat_at", postgresql_where=text("status = 'running'")),
    )

    id: Mapped[uuid.UUID] = new_id()
    user_id: Mapped[uuid.UUID] = owner()
    kind: Mapped[str]
    status: Mapped[str] = mapped_column(server_default="queued")
    step: Mapped[str | None]
    payload: Mapped[Json]
    result: Mapped[Json | None]
    error: Mapped[Json | None]
    attempts: Mapped[int] = mapped_column(server_default="0")
    run_after: Mapped[datetime] = mapped_column(server_default=func.now())
    heartbeat_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = created()
    finished_at: Mapped[datetime | None]


class File(Base):
    __tablename__ = "files"

    id: Mapped[uuid.UUID] = new_id()
    user_id: Mapped[uuid.UUID] = owner()
    storage_key: Mapped[str] = mapped_column(unique=True)
    media_type: Mapped[str]
    filename: Mapped[str]
    size_bytes: Mapped[int]
    created_at: Mapped[datetime] = created()


class Render(Base):
    """A finished PDF or Word file, kept so the same content is not made twice."""

    __tablename__ = "renders"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    key: Mapped[str] = mapped_column(primary_key=True)
    file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("files.id", ondelete="CASCADE"), index=True)
    page_count: Mapped[int | None]
    warnings: Mapped[list[Any]]
    created_at: Mapped[datetime] = created()


# --- resumes


class Template(Base):
    __tablename__ = "templates"
    __table_args__ = (
        one_of("kind", "builtin", "private"),
        CheckConstraint("(kind = 'private') = (owner_id IS NOT NULL)", name="private_has_owner"),
    )

    id: Mapped[uuid.UUID] = new_id()
    owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str]
    slug: Mapped[str | None] = mapped_column(unique=True)
    name: Mapped[str]
    description: Mapped[str]
    author: Mapped[str | None]
    license: Mapped[str | None]
    source_url: Mapped[str | None]
    position: Mapped[int] = mapped_column(server_default="0")
    created_at: Mapped[datetime] = created()


class JobDescription(Base):
    __tablename__ = "job_descriptions"

    id: Mapped[uuid.UUID] = new_id()
    user_id: Mapped[uuid.UUID] = owner()
    company: Mapped[str | None]
    role_title: Mapped[str | None]
    source_url: Mapped[str | None]
    text: Mapped[str]
    requirements: Mapped[list[Any] | None]
    created_at: Mapped[datetime] = created()


class Resume(Base):
    __tablename__ = "resumes"
    __table_args__ = (
        one_of("kind", "base", "tailored"),
        one_of("working_render_mode", "template", "original_file"),
        CheckConstraint(
            "(working_render_mode = 'template') = (working_template_id IS NOT NULL)", name="mode_has_template"
        ),
        Index(None, "user_id", "updated_at"),
    )

    id: Mapped[uuid.UUID] = new_id()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str]
    kind: Mapped[str]
    archived: Mapped[bool] = mapped_column(server_default=text("false"))
    base_resume_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("resumes.id", ondelete="SET NULL"), index=True
    )
    job_description_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("job_descriptions.id", ondelete="SET NULL"), index=True
    )

    working_content: Mapped[Json]
    working_render_mode: Mapped[str]
    working_template_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("templates.id"), index=True)
    working_rev: Mapped[int] = mapped_column(server_default="1")
    working_hash: Mapped[str]
    working_updated_at: Mapped[datetime] = created()

    latest_version: Mapped[int] = mapped_column(server_default="0")
    latest_hash: Mapped[str] = mapped_column(server_default="")
    thumbnail_file_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("files.id", ondelete="SET NULL"), index=True
    )

    # Set when the resume came from a Word file whose design can be kept.
    source_file_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("files.id"), index=True)
    source_content: Mapped[Json | None]
    source_map: Mapped[Json | None]
    keep_look_reason: Mapped[str | None]

    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()

    job: Mapped[JobDescription | None] = relationship(viewonly=True)


class ResumeVersion(Base):
    """A saved snapshot. Only page_count is ever filled in later, when the file is first made."""

    __tablename__ = "resume_versions"
    __table_args__ = (
        UniqueConstraint("resume_id", "number"),
        one_of("origin", "import", "manual", "tailoring", "restore"),
        one_of("render_mode", "template", "original_file"),
    )

    id: Mapped[uuid.UUID] = new_id()
    resume_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("resumes.id", ondelete="CASCADE"))
    number: Mapped[int]
    origin: Mapped[str]
    note: Mapped[str | None]
    content: Mapped[Json]
    content_hash: Mapped[str]
    render_mode: Mapped[str]
    template_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("templates.id"), index=True)
    page_count: Mapped[int | None]
    created_at: Mapped[datetime] = created()


class Import(Base):
    __tablename__ = "imports"
    __table_args__ = (
        one_of("status", "processing", "needs_review", "confirmed", "failed"),
        one_of("source_kind", "docx", "doc", "pdf", "tex", "zip", "summary"),
        Index(None, "user_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = new_id()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(server_default="processing")
    task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tasks.id"), index=True)
    source_kind: Mapped[str]
    source_filename: Mapped[str | None]
    source_size: Mapped[int | None]
    file_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("files.id"), index=True)
    preview_file_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("files.id"), index=True)
    docx_file_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("files.id"), index=True)
    summary_text: Mapped[str | None]
    template_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("templates.id"), index=True)
    content: Mapped[Json | None]
    extracted_content: Mapped[Json | None]
    rev: Mapped[int] = mapped_column(server_default="1")
    flags: Mapped[list[Any]] = mapped_column(server_default=text("'[]'::jsonb"))
    source_map: Mapped[Json | None]
    source_pages: Mapped[int | None]
    keep_look_reason: Mapped[str | None]
    resume_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("resumes.id", ondelete="SET NULL"), index=True)
    error: Mapped[Json | None]
    created_at: Mapped[datetime] = created()


# --- tailoring


class Tailoring(Base):
    __tablename__ = "tailorings"
    __table_args__ = (one_of("status", "processing", "ready", "applied", "discarded", "failed"),)

    id: Mapped[uuid.UUID] = new_id()
    user_id: Mapped[uuid.UUID] = owner()
    resume_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("resumes.id", ondelete="CASCADE"), index=True)
    base_version: Mapped[int]
    job_description_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("job_descriptions.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[str] = mapped_column(server_default="processing")
    task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tasks.id"), index=True)
    coverage: Mapped[Json | None]
    gaps: Mapped[list[Any]] = mapped_column(server_default=text("'[]'::jsonb"))
    result_resume_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("resumes.id", ondelete="SET NULL"), index=True
    )
    error: Mapped[Json | None]
    ai_usage: Mapped[Json | None]
    created_at: Mapped[datetime] = created()


class Suggestion(Base):
    __tablename__ = "suggestions"
    __table_args__ = (
        one_of("type", "rewrite", "reorder", "hide", "add_skill"),
        one_of("decision", "pending", "accepted", "edited", "rejected"),
        UniqueConstraint("tailoring_id", "position"),
    )

    id: Mapped[uuid.UUID] = new_id()
    tailoring_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tailorings.id", ondelete="CASCADE"))
    position: Mapped[int]
    type: Mapped[str]
    target: Mapped[Json]
    change: Mapped[Json]  # {"before": ..., "after": ...}, depending on the type
    reason: Mapped[str]
    requirement_ids: Mapped[list[Any]]
    flags: Mapped[list[Any]]
    decision: Mapped[str] = mapped_column(server_default="pending")
    edited_text: Mapped[str | None]


class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (
        one_of("status", "saved", "applied", "interviewing", "offer", "rejected", "withdrawn"),
        Index(None, "user_id", "updated_at"),
    )

    id: Mapped[uuid.UUID] = new_id()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    # Deleting a job description that an application still uses is refused.
    job_description_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("job_descriptions.id"), index=True)
    resume_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("resumes.id", ondelete="SET NULL"), index=True)
    version_number: Mapped[int | None]
    status: Mapped[str]
    applied_on: Mapped[date | None]
    notes: Mapped[str | None]
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()

    job: Mapped[JobDescription] = relationship(viewonly=True)
    resume: Mapped[Resume | None] = relationship(viewonly=True)
