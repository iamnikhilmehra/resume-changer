"""Passwords, random tokens, and rate limits."""

import hashlib
import secrets
import threading
from datetime import UTC, datetime

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import Engine
from sqlalchemy.dialects.postgresql import insert

from app.errors import rate_limited
from app.models import RateLimit

_hasher = PasswordHasher()
# Each hash uses 64 MB, so only a few run at once.
_slots = threading.BoundedSemaphore(4)
# Checked when an email has no account, so that case takes as long as a wrong password.
_DUMMY_HASH = _hasher.hash("no account uses this password")


def hash_password(password: str) -> str:
    with _slots:
        return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        with _slots:
            _hasher.verify(password_hash or _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return password_hash is not None


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


class RateLimiter:
    """Counts attempts in fixed windows. Counts are saved at once, even if the request then fails."""

    def __init__(self, engine: Engine):
        self._engine = engine

    def allow(self, key: str, limit: int, seconds: int) -> int | None:
        """Count one attempt. Returns the seconds to wait if it is over the limit, else None."""
        now = datetime.now(UTC).timestamp()
        start = datetime.fromtimestamp(now - now % seconds, UTC)
        statement = (
            insert(RateLimit)
            .values(key=key, window_start=start, count=1)
            .on_conflict_do_update(index_elements=["key", "window_start"], set_={"count": RateLimit.count + 1})
            .returning(RateLimit.count)
        )
        with self._engine.begin() as connection:
            count = connection.execute(statement).scalar_one()
        return None if count <= limit else max(1, int(seconds - now % seconds))

    def check(self, key: str, limit: int, seconds: int) -> None:
        wait = self.allow(key, limit, seconds)
        if wait is not None:
            raise rate_limited(wait)

    def clear(self, key: str) -> None:
        with self._engine.begin() as connection:
            connection.execute(RateLimit.__table__.delete().where(RateLimit.key == key))
