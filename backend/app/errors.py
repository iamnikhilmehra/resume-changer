"""The one error shape the API uses, and how exceptions turn into it."""

import logging
import uuid
from contextvars import ContextVar
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

log = logging.getLogger(__name__)
request_id: ContextVar[str] = ContextVar("request_id", default="")


class ApiError(Exception):
    """An error with a message that is safe to show to the user."""

    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        *,
        fields: dict[str, str] | None = None,
        details: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ):
        super().__init__(code)
        self.status, self.code, self.message = status, code, message
        self.fields, self.details, self.headers = fields, details, headers

    def body(self) -> dict[str, Any]:
        body: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.fields:
            body["fields"] = self.fields
        if self.details:
            body["details"] = self.details
        body["request_id"] = request_id.get() or uuid.uuid4().hex
        return body


def not_found(what: str = "This item") -> ApiError:
    return ApiError(404, "not_found", f"{what} was not found.")


def invalid(field: str, message: str) -> ApiError:
    return ApiError(422, "validation_error", "Please check the highlighted fields.", fields={field: message})


def wrong_state(message: str) -> ApiError:
    return ApiError(409, "wrong_state", message)


def stale_rev(current: dict[str, Any]) -> ApiError:
    return ApiError(409, "stale_rev", "This was changed somewhere else.", details={"current": current})


def rate_limited(retry_after: int) -> ApiError:
    return ApiError(
        429,
        "rate_limited",
        "Too many attempts. Please wait a little and try again.",
        headers={"Retry-After": str(retry_after)},
    )


def respond(error: ApiError) -> JSONResponse:
    return JSONResponse({"error": error.body()}, status_code=error.status, headers=error.headers)


def _field_name(location: tuple[Any, ...]) -> str:
    parts = [str(p) for p in location if p not in ("body", "query", "path", "header")]
    return ".".join(parts) or "body"


def _validation(error: RequestValidationError) -> ApiError:
    if any(e["type"] == "json_invalid" for e in error.errors()):
        return ApiError(422, "validation_error", "The request is not valid JSON.")
    fields: dict[str, str] = {}
    for item in error.errors():
        message = item["msg"].removeprefix("Value error, ")
        fields.setdefault(_field_name(item["loc"]), message)
    return ApiError(422, "validation_error", "Please check the highlighted fields.", fields=fields)


def _http(error: HTTPException) -> ApiError:
    if error.status_code == 404:
        return not_found("This page")
    if error.status_code == 405:
        return ApiError(405, "method_not_allowed", "This action is not available here.", headers=error.headers)
    return ApiError(error.status_code, "bad_request", "The request could not be read.")


def install(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    def on_api_error(_: Request, error: ApiError) -> JSONResponse:
        return respond(error)

    @app.exception_handler(RequestValidationError)
    def on_validation(_: Request, error: RequestValidationError) -> JSONResponse:
        return respond(_validation(error))

    @app.exception_handler(HTTPException)
    def on_http(_: Request, error: HTTPException) -> JSONResponse:
        return respond(_http(error))

    @app.exception_handler(Exception)
    def on_crash(_: Request, error: Exception) -> JSONResponse:
        log.exception("Unhandled error", exc_info=error)
        return respond(ApiError(500, "server_error", "Something went wrong on our side. Please try again."))
