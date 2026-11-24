"""Sign-up, sign-in, sessions and monthly usage."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import Settings
from app.errors import ApiError
from app.models import EmailToken, LoginSession, UsageEvent, User
from app.security import hash_password, hash_token, new_token, verify_password

TOKEN_LIFETIME = {"verify": timedelta(hours=24), "reset": timedelta(hours=1)}
GOOGLE_ISSUERS = {"https://accounts.google.com", "accounts.google.com"}


def now() -> datetime:
    return datetime.now(UTC)


def find_user(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email))


# --- sign-up


def sign_up(db: Session, name: str, email: str, password: str) -> tuple[User, str | None]:
    """Create or replace an unverified account. The token is None if the email already has an account."""
    password_hash = hash_password(password)  # done in every case, so the timing does not tell them apart
    user, is_new = _find_or_add(db, User(name=name, email=email, password_hash=password_hash))
    if user.email_verified_at:
        return user, None
    if not is_new:
        user.name, user.password_hash = name, password_hash
    return user, issue_token(db, user, "verify")


def _find_or_add(db: Session, user: User) -> tuple[User, bool]:
    """The account for this email. Two requests at the same moment end up with the same one."""
    existing = find_user(db, user.email)
    if existing:
        return existing, False
    try:
        with db.begin_nested():
            db.add(user)
    except IntegrityError:
        return db.scalars(select(User).where(User.email == user.email)).one(), False
    return user, True


def issue_token(db: Session, user: User, purpose: str) -> str:
    """A new link replaces any earlier one for the same purpose."""
    db.execute(delete(EmailToken).where(EmailToken.user_id == user.id, EmailToken.purpose == purpose))
    token = new_token()
    db.add(
        EmailToken(
            user_id=user.id,
            purpose=purpose,
            token_hash=hash_token(token),
            expires_at=now() + TOKEN_LIFETIME[purpose],
        )
    )
    return token


def use_token(db: Session, token: str, purpose: str) -> User:
    """Spend a link. The update itself is the check, so two requests cannot both succeed."""
    user_id = db.scalar(
        update(EmailToken)
        .where(
            EmailToken.token_hash == hash_token(token),
            EmailToken.purpose == purpose,
            EmailToken.used_at.is_(None),
            EmailToken.expires_at > func.now(),
        )
        .values(used_at=func.now())
        .returning(EmailToken.user_id)
    )
    user = db.get(User, user_id) if user_id else None
    if user is None:
        raise ApiError(422, "link_expired", "This link has expired or was already used.")
    return user


def verify_email(db: Session, token: str) -> User:
    user = use_token(db, token, "verify")
    user.email_verified_at = user.email_verified_at or now()
    return user


def reset_password(db: Session, token: str, password: str) -> None:
    user = use_token(db, token, "reset")
    user.password_hash = hash_password(password)
    user.email_verified_at = user.email_verified_at or now()  # the link proved they own the address
    end_all_sessions(db, user.id)


# --- sign-in


def sign_in(db: Session, email: str, password: str) -> User:
    user = find_user(db, email)
    if not verify_password(user.password_hash if user else None, password) or user is None:
        raise ApiError(401, "invalid_credentials", "Wrong email or password.")
    if user.email_verified_at is None:
        raise ApiError(403, "email_not_verified", "Please confirm your email address first.")
    return user


def google_user(db: Session, claims: dict[str, Any], client_id: str, nonce: str) -> User | None:
    """Find or create the account for a Google identity. None if the claims cannot be trusted."""
    trusted = (
        claims.get("iss") in GOOGLE_ISSUERS
        and claims.get("aud") == client_id
        and claims.get("nonce") == nonce
        and claims.get("email_verified") is True
        and claims.get("sub")
        and claims.get("email")
    )
    if not trusted:
        return None
    email = claims["email"].lower()
    user = db.scalar(select(User).where(User.google_sub == claims["sub"])) or find_user(db, email)
    is_new = False
    if user is None:
        name = (claims.get("name") or email.split("@")[0])[:120]
        user, is_new = _find_or_add(db, User(email=email, name=name))
    if not is_new and user.email_verified_at is None:
        # Whoever set this password never proved they own the address.
        user.password_hash = None
        end_all_sessions(db, user.id)
    user.google_sub = claims["sub"]
    user.email_verified_at = user.email_verified_at or now()
    db.flush()
    return user


def start_session(db: Session, user: User, settings: Settings) -> str:
    token = new_token()
    db.add(
        LoginSession(
            user_id=user.id,
            token_hash=hash_token(token),
            expires_at=now() + timedelta(days=settings.session_days),
        )
    )
    return token


def session_user(db: Session, token: str) -> User | None:
    return db.scalar(
        select(User)
        .join(LoginSession, LoginSession.user_id == User.id)
        .where(LoginSession.token_hash == hash_token(token), LoginSession.expires_at > func.now())
    )


def end_session(db: Session, token: str) -> None:
    db.execute(delete(LoginSession).where(LoginSession.token_hash == hash_token(token)))


def end_all_sessions(db: Session, user_id: uuid.UUID) -> None:
    db.execute(delete(LoginSession).where(LoginSession.user_id == user_id))


# --- monthly usage


def month_bounds(moment: datetime) -> tuple[datetime, datetime]:
    start = moment.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return start, (start + timedelta(days=32)).replace(day=1)


def used_this_month(db: Session, user_id: uuid.UUID, kind: str) -> int:
    start, _ = month_bounds(now())
    return (
        db.scalar(
            select(func.count())
            .select_from(UsageEvent)
            .where(
                UsageEvent.user_id == user_id,
                UsageEvent.kind == kind,
                UsageEvent.created_at >= start,
                UsageEvent.refunded_at.is_(None),
            )
        )
        or 0
    )


def spend_usage(db: Session, user: User, kind: str, limit: int, task_id: uuid.UUID) -> None:
    """Use one of the monthly allowance. Locks the user so two requests cannot share the last one."""
    db.execute(select(User.id).where(User.id == user.id).with_for_update(key_share=True))
    if used_this_month(db, user.id, kind) >= limit:
        _, resets_at = month_bounds(now())
        raise ApiError(
            429,
            "usage_limit_reached",
            "You have used this month's allowance.",
            details={"kind": kind, "limit": limit, "resets_at": resets_at.strftime("%Y-%m-%dT%H:%M:%SZ")},
        )
    db.add(UsageEvent(user_id=user.id, kind=kind, task_id=task_id))


def refund_usage(db: Session, task_id: uuid.UUID) -> None:
    db.execute(
        update(UsageEvent)
        .where(UsageEvent.task_id == task_id, UsageEvent.refunded_at.is_(None))
        .values(refunded_at=func.now())
    )
