"""Pieces shared by all endpoints."""

import base64
import json
import re
import uuid
from collections.abc import Callable, Iterator
from datetime import datetime
from typing import Annotated, Any

from fastapi import Depends, Query, Request
from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from sqlalchemy import Select, tuple_
from sqlalchemy.orm import InstrumentedAttribute, Session

from app import accounts
from app.content.models import one_line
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
    part = r"[^@\s\x00-\x1f\x7f-\x9f]+"
    if len(value) > 254 or not re.fullmatch(rf"{part}@{part}\.{part}", value):
        raise ValueError("Enter a valid email address.")
    return value


def _web_link(value: str) -> str:
    if not re.fullmatch(r"https?://[^\s<>\"\x00-\x1f\x7f-\x9f]+", value):
        raise ValueError("Enter a link that starts with https:// or http://")
    return value


def _title(value: str) -> str:
    value = one_line(value).strip()
    if not 1 <= len(value) <= 120:
        raise ValueError("Use 1 to 120 characters.")
    return value


def _person_name(value: str) -> str:
    """A name goes into mail, so it must not be able to carry a message or a link."""
    value = value.strip()
    if not 1 <= len(value) <= 100:
        raise ValueError("Use 1 to 100 characters.")
    if re.search(r"[\x00-\x1f\x7f-\x9f\u2028\u2029<>@/\\]|www\.", value, re.IGNORECASE):
        raise ValueError("Use a name without links or symbols.")
    return value


Email = Annotated[str, AfterValidator(_email)]
Password = Annotated[str, Field(min_length=10, max_length=128)]
Title = Annotated[str, Field(max_length=500), AfterValidator(_title)]
PersonName = Annotated[str, Field(max_length=500), AfterValidator(_person_name)]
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


def _place(value: Any, order: InstrumentedAttribute[Any]) -> datetime | int:
    if order.type.python_type is datetime:
        return datetime.fromisoformat(value)
    if type(value) is not int or not 0 <= value < 2**31:
        raise ValueError("not a number this list uses")
    return value


def paginate[Row, T](
    db: Session,
    query: Select[Any],
    page: PageParams,
    order: InstrumentedAttribute[Any],
    row_id: InstrumentedAttribute[uuid.UUID],
    to_item: Callable[[Row], T],
) -> Page[T]:
    """Highest first, by a time or a number. The cursor holds the last row's place, so new rows do not shift pages."""
    if page.cursor:
        try:
            place, last_id = json.loads(base64.urlsafe_b64decode(page.cursor))
            after = (_place(place, order), uuid.UUID(last_id))
        except (ValueError, TypeError, AttributeError, OverflowError) as error:
            raise invalid("cursor", "This page link is not valid.") from error
        query = query.where(tuple_(order, row_id) < after)
    rows = list(db.scalars(query.order_by(order.desc(), row_id.desc()).limit(page.limit + 1)))
    cursor = None
    if len(rows) > page.limit:
        rows.pop()
        last = rows[-1]
        value = getattr(last, order.key)
        key = [value.isoformat() if isinstance(value, datetime) else value, str(getattr(last, row_id.key))]
        cursor = base64.urlsafe_b64encode(json.dumps(key).encode()).decode()
    return Page(items=[to_item(r) for r in rows], next_cursor=cursor)
