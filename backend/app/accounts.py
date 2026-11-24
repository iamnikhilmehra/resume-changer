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
MAX_REFUNDS = 5  # per kind, per month
GOOGLE_ISSUERS = {"https://accounts.google.com", "accounts.google.com"}


def now() -> datetime:
    return datetime.now(UTC)


def find_user(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email))


# --- sign-up


def sign_up(db: Session, name: str, email: str, password: str) -> tuple[User, str | None]:
    """Start a sign-up. The token is None if the email already has a confirmed account.

    The password stays with this sign-up's own link until that link is confirmed. Anyone can sign up with
    someone else's address, before or after its owner does, and all the links arrive in the owner's mailbox.
    """
    password_hash = hash_password(password)  # done in every case, so the timing does not tell them apart
    user, _ = _find_or_add(db, User(name=name, email=email))
    if user.email_verified_at:
        return user, None
    return user, _add_token(db, user, "verify", name, password_hash)


def resend_verification(db: Session, user: User) -> str | None:
    """A new link for the latest sign-up, with the same password."""
    latest = _latest_sign_up(db, user)
    return _add_token(db, user, "verify", latest.name, latest.password_hash) if latest else None


def _latest_sign_up(db: Session, user: User) -> EmailToken | None:
    return db.scalar(
        select(EmailToken)
        .where(EmailToken.user_id == user.id, EmailToken.purpose == "verify")
        .order_by(EmailToken.created_at.desc(), EmailToken.id)
        .limit(1)
    )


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


def issue_reset_token(db: Session, user: User) -> str:
    """A new link replaces any earlier one."""
    _drop_tokens(db, user.id, "reset")
    return _add_token(db, user, "reset")


def _add_token(
    db: Session, user: User, purpose: str, name: str | None = None, password_hash: str | None = None
) -> str:
    token = new_token()
    db.add(
        EmailToken(
            user_id=user.id,
            purpose=purpose,
            token_hash=hash_token(token),
            expires_at=now() + TOKEN_LIFETIME[purpose],
            name=name,
            password_hash=password_hash,
        )
    )
    return token


def _drop_tokens(db: Session, user_id: uuid.UUID, purpose: str) -> None:
    db.execute(delete(EmailToken).where(EmailToken.user_id == user_id, EmailToken.purpose == purpose))


def _link_expired() -> ApiError:
    return ApiError(422, "link_expired", "This link has expired or was already used.")


def verify_email(db: Session, token: str, password: str) -> User:
    """Confirm a sign-up. It takes the link and the password of that same sign-up."""
    sign_up = db.scalar(
        select(EmailToken)
        .where(
            EmailToken.token_hash == hash_token(token),
            EmailToken.purpose == "verify",
            EmailToken.expires_at > func.now(),
        )
        .with_for_update(key_share=True)
    )
    if sign_up is None:
        raise _link_expired()
    if not verify_password(sign_up.password_hash, password):
        raise ApiError(401, "invalid_credentials", "This is not the password you signed up with.")
    user = db.get_one(User, sign_up.user_id)
    user.name, user.password_hash, user.email_verified_at = sign_up.name, sign_up.password_hash, now()
    _drop_tokens(db, user.id, "verify")
    return user


def reset_password(db: Session, token: str, password: str) -> None:
    """Choose a new password. The update itself is the check, so a link cannot be used twice at once."""
    user_id = db.scalar(
        update(EmailToken)
        .where(
            EmailToken.token_hash == hash_token(token),
            EmailToken.purpose == "reset",
            EmailToken.used_at.is_(None),
            EmailToken.expires_at > func.now(),
        )
        .values(used_at=func.now())
        .returning(EmailToken.user_id)
    )
    if user_id is None:
        raise _link_expired()
    user = db.get_one(User, user_id)
    user.password_hash = hash_password(password)
    user.email_verified_at = user.email_verified_at or now()  # the link proved they own the address
    _drop_tokens(db, user.id, "verify")
    end_all_sessions(db, user.id)


# --- sign-in


def sign_in(db: Session, email: str, password: str) -> User:
    user = find_user(db, email)
    password_hash = user.password_hash if user else None
    if user and user.email_verified_at is None:
        waiting = _latest_sign_up(db, user)
        password_hash = waiting.password_hash if waiting else None
    if not verify_password(password_hash, password) or user is None:
        raise ApiError(401, "invalid_credentials", "Wrong email or password.")
    if user.email_verified_at is None:
        raise ApiError(403, "email_not_verified", "Please confirm your email address first.")
    return user


def _google_runs(email: str, claims: dict[str, Any]) -> bool:
    """Whether Google itself hands out this address. For others it only knows that it was confirmed once."""
    return email.endswith(("@gmail.com", "@googlemail.com")) or bool(claims.get("hd"))


def google_user(db: Session, claims: dict[str, Any], client_id: str, nonce: str) -> User | None:
    """Find or create the account for a Google identity. None if it cannot be trusted."""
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
    known = db.scalar(select(User).where(User.google_sub == claims["sub"]))
    if known:
        return known
    email = claims["email"].lower()
    if not _google_runs(email, claims):
        return None
    name = " ".join((claims.get("name") or email.split("@")[0]).split())[:100]
    user, _ = _find_or_add(db, User(email=email, name=name))
    if user.google_sub is not None:
        return None  # the address now belongs to a different Google account
    if user.email_verified_at is None:
        # Whoever started a sign-up with this address never proved they own it.
        user.password_hash = None
        _drop_tokens(db, user.id, "verify")
        user.email_verified_at = now()
    user.google_sub = claims["sub"]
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
    """Give a use back. Limited each month, so failing on purpose is not a way to use the AI for free."""
    event = db.scalar(select(UsageEvent).where(UsageEvent.task_id == task_id, UsageEvent.refunded_at.is_(None)))
    if event is None:
        return
    db.execute(select(User.id).where(User.id == event.user_id).with_for_update(key_share=True))
    start, _ = month_bounds(now())
    refunded = select(func.count()).where(
        UsageEvent.user_id == event.user_id, UsageEvent.kind == event.kind, UsageEvent.refunded_at >= start
    )
    if (db.scalar(refunded) or 0) < MAX_REFUNDS:
        event.refunded_at = now()
