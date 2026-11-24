import json
import re
import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Query, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import Field

from app import accounts
from app.api.common import SESSION_COOKIE, Body, Ctx, CurrentUser, Db, Email, Out, Password, PersonName
from app.context import AppContext
from app.errors import invalid
from app.google import GoogleError, authorize_url
from app.models import User
from app.security import hash_token, new_token
from app.storage import user_folder

router = APIRouter(tags=["Account"])
GOOGLE_COOKIE = "rc_google"
GOOGLE_PATH = "/api/v1/auth/google"
Token = Annotated[str, Field(min_length=1, max_length=200)]


class UserOut(Out):
    id: uuid.UUID
    name: str
    email: str
    has_password: bool
    created_at: datetime


class Allowance(Out):
    used: int
    limit: int


class Usage(Out):
    resets_at: datetime
    tailorings: Allowance
    imports: Allowance


class UserResponse(Out):
    user: UserOut


class MeResponse(UserResponse):
    usage: Usage


class Accepted(Out):
    status: str = "accepted"


class SignupBody(Body):
    name: PersonName
    email: Email
    password: Password


class EmailBody(Body):
    email: Email


class TokenBody(Body):
    token: Token


class LoginBody(Body):
    email: Email
    password: Annotated[str, Field(max_length=128)]


class VerifyBody(TokenBody):
    password: Annotated[str, Field(max_length=128)]


class ResetBody(TokenBody):
    password: Password


class NameBody(Body):
    name: PersonName


class DeleteBody(Body):
    confirm_email: Email


def user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        name=user.name,
        email=user.email,
        has_password=user.password_hash is not None,
        created_at=user.created_at,
    )


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def set_session_cookie(response: Response, ctx: AppContext, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=ctx.settings.session_days * 86400,
        httponly=True,
        secure=ctx.settings.is_production,
        samesite="lax",
        path="/",
    )


# --- mail


def mail_verify_link(ctx: AppContext, user: User, token: str) -> None:
    """Nothing in this mail comes from the person who signed up: they may not own the address."""
    ctx.mailer.send(
        user.email,
        "Confirm your email for Resume Changer",
        "Hello,\n\nOpen this link within 24 hours and enter the password you signed up with:\n"
        f"{ctx.settings.app_url}/verify-email?token={token}\n\n"
        "If you did not sign up, ignore this mail. Nothing will happen.\n",
    )


def mail_already_registered(ctx: AppContext, user: User) -> None:
    ctx.mailer.send(
        user.email,
        "You already have a Resume Changer account",
        "Hello,\n\nSomeone tried to sign up with this email, which already has an account. "
        f"If it was you, sign in here:\n{ctx.settings.app_url}/login\n\n"
        "If it was not you, nothing has changed and you can ignore this mail.\n",
    )


def mail_reset_link(ctx: AppContext, user: User, token: str) -> None:
    ctx.mailer.send(
        user.email,
        "Reset your Resume Changer password",
        "Hello,\n\nOpen this link within 1 hour to choose a new password:\n"
        f"{ctx.settings.app_url}/reset-password?token={token}\n\n"
        "If you did not ask for this, ignore this mail. Your password has not changed.\n",
    )


# --- sign-up


@router.post("/auth/signup", status_code=202)
def sign_up(body: SignupBody, request: Request, ctx: Ctx, db: Db, later: BackgroundTasks) -> Accepted:
    ctx.limiter.check(f"signup:{client_ip(request)}", 20, 3600)
    user, token = accounts.sign_up(db, body.name, body.email, body.password)
    db.commit()
    # Mail goes out after the response, so its timing does not reveal whether the email was known.
    if ctx.limiter.allow(f"mail:{user.email}", 5, 3600) is None:
        if token:
            later.add_task(mail_verify_link, ctx, user, token)
        else:
            later.add_task(mail_already_registered, ctx, user)
    return Accepted()


@router.post("/auth/verify-email")
def verify_email(body: VerifyBody, request: Request, response: Response, ctx: Ctx, db: Db) -> UserResponse:
    ctx.limiter.check(f"verify-ip:{client_ip(request)}", 100, 900)
    ctx.limiter.check(f"verify:{hash_token(body.token).hex()}", 10, 900)
    user = accounts.verify_email(db, body.token, body.password)
    token = accounts.start_session(db, user, ctx.settings)
    db.commit()
    set_session_cookie(response, ctx, token)
    return UserResponse(user=user_out(user))


@router.post("/auth/resend-verification", status_code=202)
def resend_verification(body: EmailBody, request: Request, ctx: Ctx, db: Db, later: BackgroundTasks) -> Accepted:
    ctx.limiter.check(f"resend:{client_ip(request)}", 20, 3600)
    user = accounts.find_user(db, body.email)
    if user and not user.email_verified_at and ctx.limiter.allow(f"mail:{user.email}", 5, 3600) is None:
        token = accounts.resend_verification(db, user)
        db.commit()
        if token:
            later.add_task(mail_verify_link, ctx, user, token)
    return Accepted()


# --- sign-in


@router.post("/auth/login")
def log_in(body: LoginBody, request: Request, response: Response, ctx: Ctx, db: Db) -> UserResponse:
    ip = client_ip(request)
    key = f"login:{body.email}:{ip}"
    ctx.limiter.check(key, 10, 900)
    ctx.limiter.check(f"login-email:{body.email}", 100, 900)
    ctx.limiter.check(f"login-ip:{ip}", 100, 900)
    user = accounts.sign_in(db, body.email, body.password)
    token = accounts.start_session(db, user, ctx.settings)
    db.commit()
    ctx.limiter.clear(key)
    set_session_cookie(response, ctx, token)
    return UserResponse(user=user_out(user))


@router.post("/auth/logout", status_code=204)
def log_out(request: Request, response: Response, db: Db) -> None:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        accounts.end_session(db, token)
        db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")


@router.post("/auth/forgot-password", status_code=202)
def forgot_password(body: EmailBody, request: Request, ctx: Ctx, db: Db, later: BackgroundTasks) -> Accepted:
    ctx.limiter.check(f"forgot:{client_ip(request)}", 20, 3600)
    user = accounts.find_user(db, body.email)
    if user and ctx.limiter.allow(f"mail:{user.email}", 5, 3600) is None:
        token = accounts.issue_reset_token(db, user)
        db.commit()
        later.add_task(mail_reset_link, ctx, user, token)
    return Accepted()


@router.post("/auth/reset-password", status_code=204)
def reset_password(body: ResetBody, db: Db) -> None:
    accounts.reset_password(db, body.token, body.password)
    db.commit()


# --- Google


def safe_next(value: str) -> str:
    """Only paths on our own site, so a link cannot send people somewhere else after signing in."""
    return value if re.fullmatch(r"/(?![/\\])[^\s\\]*", value) else "/dashboard"


def google_redirect_uri(ctx: AppContext) -> str:
    return f"{ctx.settings.app_url}{GOOGLE_PATH}/callback"


@router.get("/auth/google/start", response_class=RedirectResponse, status_code=303)
def google_start(ctx: Ctx, next: Annotated[str, Query(max_length=500)] = "/dashboard") -> RedirectResponse:
    if ctx.google is None:
        return RedirectResponse(f"{ctx.settings.app_url}/login?error=google_failed", status_code=303)
    attempt = {"state": new_token(), "nonce": new_token(), "verifier": new_token(), "next": safe_next(next)}
    url = authorize_url(
        ctx.settings.google_client_id,
        google_redirect_uri(ctx),
        attempt["state"],
        attempt["nonce"],
        attempt["verifier"],
    )
    response = RedirectResponse(url, status_code=303)
    response.set_cookie(
        GOOGLE_COOKIE,
        json.dumps(attempt).encode().hex(),
        max_age=600,
        httponly=True,
        secure=ctx.settings.is_production,
        samesite="lax",
        path=GOOGLE_PATH,
    )
    return response


@router.get("/auth/google/callback", response_class=RedirectResponse, status_code=303, include_in_schema=False)
def google_callback(request: Request, ctx: Ctx, db: Db, state: str = "", code: str = "") -> RedirectResponse:
    failed = RedirectResponse(f"{ctx.settings.app_url}/login?error=google_failed", status_code=303)
    failed.delete_cookie(GOOGLE_COOKIE, path=GOOGLE_PATH)
    try:
        attempt = json.loads(bytes.fromhex(request.cookies.get(GOOGLE_COOKIE, "")))
        expected, nonce, verifier = attempt["state"], attempt["nonce"], attempt["verifier"]
        target = safe_next(attempt["next"])
    except (ValueError, KeyError, TypeError):
        return failed
    if ctx.google is None or not code or state != expected:
        return failed
    try:
        claims = ctx.google.exchange(code, verifier, google_redirect_uri(ctx))
    except GoogleError:
        return failed
    user = accounts.google_user(db, claims, ctx.settings.google_client_id, nonce)
    if user is None:
        return failed
    token = accounts.start_session(db, user, ctx.settings)
    db.commit()
    done = RedirectResponse(f"{ctx.settings.app_url}{target}", status_code=303)
    done.delete_cookie(GOOGLE_COOKIE, path=GOOGLE_PATH)
    set_session_cookie(done, ctx, token)
    return done


# --- the signed-in person


@router.get("/me")
def get_me(user: CurrentUser, ctx: Ctx, db: Db) -> MeResponse:
    _, resets_at = accounts.month_bounds(accounts.now())
    return MeResponse(
        user=user_out(user),
        usage=Usage(
            resets_at=resets_at,
            tailorings=Allowance(
                used=accounts.used_this_month(db, user.id, "tailoring"), limit=ctx.settings.monthly_tailorings
            ),
            imports=Allowance(
                used=accounts.used_this_month(db, user.id, "import"), limit=ctx.settings.monthly_imports
            ),
        ),
    )


@router.patch("/me")
def update_me(body: NameBody, user: CurrentUser, db: Db) -> UserResponse:
    user.name = body.name
    db.commit()
    return UserResponse(user=user_out(user))


@router.delete("/me", status_code=204)
def delete_me(body: DeleteBody, user: CurrentUser, response: Response, ctx: Ctx, db: Db) -> None:
    if body.confirm_email != user.email:
        raise invalid("confirm_email", "This does not match your email address.")
    db.delete(user)
    db.commit()
    ctx.storage.delete_folder(user_folder(user.id))
    response.delete_cookie(SESSION_COOKIE, path="/")
