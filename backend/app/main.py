"""The web API. Run with: uvicorn app.main:build --factory"""

import logging
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from sqlalchemy import text
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app import errors
from app.api import (
    account_routes,
    application_routes,
    import_routes,
    job_routes,
    resume_routes,
    tailoring_routes,
    task_routes,
)
from app.config import Settings
from app.context import AppContext, build_context
from app.errors import ApiError
from app.tasks.worker import Worker

log = logging.getLogger(__name__)
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
MEGABYTE = 1024 * 1024


def too_large() -> ApiError:
    return ApiError(413, "file_too_large", "This is too large to send.")


class RequestRules:
    """Gives each request an id, refuses changes sent by other sites, and writes one log line."""

    def __init__(self, app: ASGIApp, allowed_origins: set[str], max_upload: int):
        self.app, self.allowed_origins, self.max_upload = app, allowed_origins, max_upload

    def is_cross_site(self, scope: Scope) -> bool:
        if scope["method"] in SAFE_METHODS:
            return False
        headers = Headers(scope=scope)
        origin = headers.get("origin")
        if origin is not None:
            return origin not in self.allowed_origins
        return headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none")

    def body_limit(self, scope: Scope) -> int:
        kind = Headers(scope=scope).get("content-type", "")
        return self.max_upload + MEGABYTE if kind.startswith("multipart/") else MEGABYTE

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        identifier = uuid.uuid4().hex
        errors.request_id.set(identifier)
        started, status = time.perf_counter(), 500

        async def send_with_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = identifier
                headers["X-Content-Type-Options"] = "nosniff"
            await send(message)

        limit, received = self.body_limit(scope), 0

        async def receive_limited() -> Message:
            """Stops reading a body that is sent without saying how large it is."""
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > limit:
                raise too_large()
            return message

        try:
            length = Headers(scope=scope).get("content-length", "")
            if length.isdigit() and int(length) > limit:
                await errors.respond(too_large())(scope, receive, send_with_id)
            elif self.is_cross_site(scope):
                refusal = ApiError(403, "forbidden_origin", "This request came from another site.")
                await errors.respond(refusal)(scope, receive, send_with_id)
            else:
                await self.app(scope, receive_limited, send_with_id)
        finally:
            took = (time.perf_counter() - started) * 1000
            log.info("%s %s %s %.0fms id=%s", scope["method"], scope["path"], status, took, identifier)


def create_app(ctx: AppContext) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        worker = Worker(ctx) if ctx.settings.run_worker_in_api else None
        if worker:
            worker.start()
        yield
        if worker:
            worker.stop()

    app = FastAPI(
        title="Resume Changer API",
        version="0.1.0",
        lifespan=lifespan,
        generate_unique_id_function=lambda route: route.name,
    )
    app.state.ctx = ctx
    errors.install(app)
    app.add_middleware(
        RequestRules,
        allowed_origins=ctx.settings.allowed_origins,
        max_upload=ctx.settings.max_upload_bytes,
    )

    api = APIRouter(prefix="/api/v1")
    for routes in (
        account_routes,
        resume_routes,
        import_routes,
        job_routes,
        tailoring_routes,
        application_routes,
        task_routes,
    ):
        api.include_router(routes.router)
    app.include_router(api)

    @app.get("/health", tags=["Health"])
    def health() -> dict[str, str]:
        with ctx.engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return {"status": "ok"}

    return app


def build() -> FastAPI:
    settings = Settings()
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    ctx = build_context(settings)
    ctx.prepare()
    return create_app(ctx)
