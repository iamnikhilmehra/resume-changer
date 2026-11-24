"""Making a retried request do its work only once."""

import hashlib
import uuid
from collections.abc import Callable
from typing import Any

from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.errors import invalid
from app.models import IdempotencyKey


def once(
    db: Session,
    user_id: uuid.UUID,
    endpoint: str,
    key: str | None,
    request: bytes,
    create: Callable[[], dict[str, Any]],
) -> dict[str, Any]:
    """Run `create`, or return what it returned for the same key before.

    The key and the work are saved in one transaction. A second request with the same key waits for the first,
    and if the first fails its key is gone too.
    """
    if not key:
        return create()
    request_hash = hashlib.sha256(request).hexdigest()
    where = {"user_id": user_id, "endpoint": endpoint, "key": key}
    is_new = db.execute(
        insert(IdempotencyKey)
        .values(**where, request_hash=request_hash)
        .on_conflict_do_nothing()
        .returning(IdempotencyKey.key)
    ).first()
    if not is_new:
        earlier = db.get_one(IdempotencyKey, where)
        if earlier.request_hash != request_hash or earlier.response is None:
            raise invalid("Idempotency-Key", "This key was already used for a different request.")
        return earlier.response
    response = create()
    db.execute(update(IdempotencyKey).filter_by(**where).values(response=response))
    return response
