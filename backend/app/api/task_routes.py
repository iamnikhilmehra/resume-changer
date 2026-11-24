import uuid
from datetime import datetime
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, Query, Response
from pydantic import Field

from app import resumes
from app.api.common import Ctx, CurrentUser, Db, Out
from app.errors import not_found
from app.models import Task

router = APIRouter()

TaskStep = Literal[
    "reading_file",
    "extracting_fields",
    "checking_fields",
    "reading_job",
    "matching",
    "writing_suggestions",
    "checking_facts",
]
ExportFormat = Literal["pdf", "docx", "tex"]
WarningCode = Literal[
    "page_count_increased", "text_order_suspect", "characters_replaced", "change_not_placed", "design_replaced"
]


class ErrorOut(Out):
    code: str
    message: str
    request_id: str


class WarningOut(Out):
    code: WarningCode
    message: str


class Preview(Out):
    rev: int
    pdf_url: str
    page_count: int
    warnings: list[WarningOut]


class ExportFile(Out):
    url: str
    filename: str
    format: ExportFormat
    page_count: int | None
    warnings: list[WarningOut]
    expires_at: datetime


class ImportResult(Out):
    kind: Literal["import"]
    import_id: uuid.UUID


class TailoringResult(Out):
    kind: Literal["tailoring"]
    tailoring_id: uuid.UUID


class PreviewResult(Out):
    kind: Literal["preview"]
    preview: Preview


class ExportResult(Out):
    kind: Literal["export"]
    file: ExportFile


TaskResult = Annotated[ImportResult | TailoringResult | PreviewResult | ExportResult, Field(discriminator="kind")]


class TaskOut(Out):
    id: uuid.UUID
    kind: Literal["import", "tailoring", "preview", "export"]
    status: Literal["queued", "running", "succeeded", "failed"]
    step: TaskStep | None
    result: TaskResult | None
    error: ErrorOut | None
    created_at: datetime


class TaskResponse(Out):
    task: TaskOut


def task_out(task: Task) -> TaskOut:
    return TaskOut.model_validate(task)


@router.get("/tasks/{task_id}", tags=["Tasks"])
def get_task(task_id: uuid.UUID, user: CurrentUser, db: Db) -> TaskResponse:
    task = db.get(Task, task_id)
    if task is None or task.user_id != user.id:
        raise not_found("This task")
    return TaskResponse(task=task_out(task))


@router.get("/files/{file_id}", tags=["Files"], response_class=Response)
def get_file(
    file_id: uuid.UUID, user: CurrentUser, ctx: Ctx, db: Db, download: Annotated[bool, Query()] = False
) -> Response:
    file = resumes.owned_file(db, user, file_id)
    try:
        data = ctx.storage.get(file.storage_key)
    except FileNotFoundError as error:
        raise not_found("This file") from error
    how = "attachment" if download else "inline"
    return Response(
        data,
        media_type=file.media_type,
        headers={
            "Content-Disposition": f"{how}; filename*=UTF-8''{quote(file.filename)}",
            "Cache-Control": "private, max-age=3600",
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
        },
    )
