"""Pieces shared by all endpoints."""

import base64
import json
import re
import uuid
from collections.abc import Callable, Iterator
from datetime import datetime
from typing import Annotated, Any

from fastapi import Depends, Query, Request
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import Select, tuple_
from sqlalchemy.orm import InstrumentedAttribute, Session

from app import accounts
from app.context import AppContext
from app.errors import ApiError, invalid
from app.models import User

SESSION_COOKIE = "rc_session"


class Body(BaseModel):
    """A request body. Fields we do not know are refused."""

    model_config = ConfigDict(extra="forbid")


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True, json_schema_serialization_defaults_required=True)


def _email(value: str) -> str:
    value = value.strip().lower()
    if len(value) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
        raise ValueError("Enter a valid email address.")
    return value


def _web_link(value: str) -> str:
    if not re.fullmatch(r"https?://[^\s<>\"]+", value):
        raise ValueError("Enter a link that starts with https:// or http://")
    return value


Email = Annotated[str, AfterValidator(_email)]
Password = Annotated[str, Field(min_length=10, max_length=128)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
WebLink = Annotated[str, Field(max_length=2000), AfterValidator(_web_link)]


# --- dependencies


def get_ctx(request: Request) -> AppContext:
    return request.app.state.ctx


Ctx = Annotated[AppContext, Depends(get_ctx)]


def get_db(ctx: Ctx) -> Iterator[Session]:
    """A session for one request. Endpoints commit; anything uncommitted is rolled back."""
    with ctx.sessions() as session:
        yield session


Db = Annotated[Session, Depends(get_db)]


def get_user(request: Request, db: Db) -> User:
    token = request.cookies.get(SESSION_COOKIE)
    user = accounts.session_user(db, token) if token else None
    if user is None:
        raise ApiError(401, "not_signed_in", "Please sign in.")
    return user


CurrentUser = Annotated[User, Depends(get_user)]


# --- lists


class PageParams(BaseModel):
    limit: int
    cursor: str | None


def get_page(
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query(max_length=200)] = None,
) -> PageParams:
    return PageParams(limit=limit, cursor=cursor)


Paging = Annotated[PageParams, Depends(get_page)]


class Page[T](BaseModel):
    items: list[T]
    next_cursor: str | None


def paginate[Row, T](
    db: Session,
    query: Select[Any],
    page: PageParams,
    moment: InstrumentedAttribute[datetime],
    row_id: InstrumentedAttribute[uuid.UUID],
    to_item: Callable[[Row], T],
) -> Page[T]:
    """Newest first. The cursor holds the last row's time and id, so new rows do not shift pages."""
    if page.cursor:
        try:
            when, last_id = json.loads(base64.urlsafe_b64decode(page.cursor))
            after = (datetime.fromisoformat(when), uuid.UUID(last_id))
        except (ValueError, TypeError) as error:
            raise invalid("cursor", "This page link is not valid.") from error
        query = query.where(tuple_(moment, row_id) < after)
    rows = list(db.scalars(query.order_by(moment.desc(), row_id.desc()).limit(page.limit + 1)))
    cursor = None
    if len(rows) > page.limit:
        rows.pop()
        last = rows[-1]
        key = [getattr(last, moment.key).isoformat(), str(getattr(last, row_id.key))]
        cursor = base64.urlsafe_b64encode(json.dumps(key).encode()).decode()
    return Page(items=[to_item(r) for r in rows], next_cursor=cursor)
