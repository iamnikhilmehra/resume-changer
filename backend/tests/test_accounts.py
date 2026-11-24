from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.config import Settings
from app.context import build_context
from app.main import create_app
from tests.conftest import BASE_URL, ORIGIN, PASSWORD, error_code

SIGNUP = {"name": "Asha Rao", "email": "asha@example.com", "password": PASSWORD}


def login(client, email="asha@example.com", password=PASSWORD):
    return client.post("/auth/login", json={"email": email, "password": password})


def test_health_reports_ok(anonymous):
    response = anonymous.get(f"{ORIGIN}/health")
    assert (response.status_code, response.json()) == (200, {"status": "ok"})


# --- sign-up and email verification


def test_signup_emails_a_link_to_the_frontend_and_verifying_signs_in(anonymous, mailer):
    assert anonymous.post("/auth/signup", json=SIGNUP).status_code == 202
    assert mailer.sent[-1].to == "asha@example.com"
    assert f"{ORIGIN}/verify-email?token=" in mailer.sent[-1].text
    assert anonymous.get("/me").status_code == 401

    verified = anonymous.post(
        "/auth/verify-email", json={"token": mailer.token_for("asha@example.com"), "password": PASSWORD}
    )
    assert verified.json()["user"]["email"] == "asha@example.com"
    assert anonymous.get("/me").json()["user"]["name"] == "Asha Rao"


def test_login_before_verifying_is_refused(anonymous):
    anonymous.post("/auth/signup", json=SIGNUP)
    response = login(anonymous)
    assert (response.status_code, error_code(response)) == (403, "email_not_verified")


def test_unverified_state_is_not_revealed_without_the_password(anonymous):
    anonymous.post("/auth/signup", json=SIGNUP)
    response = login(anonymous, password="wrong password!")
    assert (response.status_code, error_code(response)) == (401, "invalid_credentials")


def test_signing_up_again_with_a_used_email_looks_the_same_but_changes_nothing(people, anonymous, mailer):
    people.sign_up("asha@example.com")
    first = anonymous.post("/auth/signup", json={**SIGNUP, "email": "new@example.com"})
    again = anonymous.post("/auth/signup", json={**SIGNUP, "password": "attacker password"})
    assert (again.status_code, again.json()) == (first.status_code, first.json())
    assert "token=" not in mailer.sent[-1].text
    assert login(anonymous, password="attacker password").status_code == 401


def test_someone_who_signed_up_before_you_cannot_get_into_your_account(anonymous, mailer):
    """Someone else may have typed this address first; their password must not survive."""
    anonymous.post("/auth/signup", json={**SIGNUP, "password": "attacker password"})
    anonymous.post("/auth/signup", json=SIGNUP)
    body = {"token": mailer.token_for("asha@example.com"), "password": PASSWORD}
    assert anonymous.post("/auth/verify-email", json=body).status_code == 200
    assert error_code(login(anonymous, password="attacker password")) == "invalid_credentials"


def test_email_case_does_not_create_a_second_account(people, anonymous):
    people.sign_up("asha@example.com")
    assert login(anonymous, email="ASHA@Example.com").status_code == 200


def test_verification_link_works_once(anonymous, mailer):
    anonymous.post("/auth/signup", json=SIGNUP)
    token = mailer.token_for("asha@example.com")
    assert anonymous.post("/auth/verify-email", json={"token": token, "password": PASSWORD}).status_code == 200
    again = anonymous.post("/auth/verify-email", json={"token": token, "password": PASSWORD})
    assert (again.status_code, error_code(again)) == (422, "link_expired")


def test_verification_link_expires(anonymous, mailer, ctx):
    anonymous.post("/auth/signup", json=SIGNUP)
    with ctx.engine.begin() as connection:
        connection.execute(text("UPDATE email_tokens SET expires_at = now() - interval '1 second'"))
    response = anonymous.post(
        "/auth/verify-email", json={"token": mailer.token_for("asha@example.com"), "password": PASSWORD}
    )
    assert error_code(response) == "link_expired"


def test_resend_verification_is_silent_about_unknown_addresses(anonymous, mailer):
    anonymous.post("/auth/signup", json=SIGNUP)
    known = anonymous.post("/auth/resend-verification", json={"email": "asha@example.com"})
    sent = len(mailer.sent)
    unknown = anonymous.post("/auth/resend-verification", json={"email": "nobody@example.com"})
    assert known.status_code == unknown.status_code == 202
    assert known.json() == unknown.json()
    assert (sent, len(mailer.sent)) == (2, 2)


# --- login, logout, sessions


def test_wrong_password_and_unknown_email_look_the_same(people, anonymous):
    people.sign_up()
    for response in (login(anonymous, password="not the password"), login(anonymous, email="no@example.com")):
        assert response.status_code == 401
        body = response.json()["error"]
        body.pop("request_id")
        assert body == {"code": "invalid_credentials", "message": "Wrong email or password."}


def test_login_cookie_is_hidden_from_scripts_and_other_sites(people, anonymous):
    people.sign_up()
    cookie = login(anonymous).headers["set-cookie"].lower()
    assert "rc_session=" in cookie and "httponly" in cookie and "samesite=lax" in cookie


def test_session_token_is_not_stored_in_the_database(client, ctx):
    token = client.cookies["rc_session"]
    with ctx.engine.begin() as connection:
        stored = connection.execute(text("SELECT token_hash FROM sessions")).scalar_one()
    assert token not in str(stored)


def test_logout_ends_the_session_on_the_server(client, people):
    token = client.cookies["rc_session"]
    assert client.post("/auth/logout").status_code == 204
    replay = people.new_client(cookies={"rc_session": token})
    assert replay.get("/me").status_code == 401


def test_expired_session_is_refused(client, ctx):
    with ctx.engine.begin() as connection:
        connection.execute(text("UPDATE sessions SET expires_at = now() - interval '1 second'"))
    response = client.get("/me")
    assert (response.status_code, error_code(response)) == (401, "not_signed_in")


def test_sessions_last_thirty_days(client, ctx):
    with ctx.engine.begin() as connection:
        left = connection.execute(text("SELECT expires_at - now() FROM sessions")).scalar_one()
    assert timedelta(days=29) < left <= timedelta(days=30)


def test_repeated_wrong_passwords_are_slowed_down(people, anonymous):
    people.sign_up()
    codes = [login(anonymous, password="not the password").status_code for _ in range(11)]
    assert codes[:10] == [401] * 10
    assert codes[10] == 429
    limited = login(anonymous)
    assert error_code(limited) == "rate_limited"
    assert 0 < int(limited.headers["retry-after"]) <= 900


# --- password reset


def test_password_reset_changes_the_password_and_ends_other_sessions(client, anonymous, mailer):
    anonymous.post("/auth/forgot-password", json={"email": "asha@example.com"})
    assert f"{ORIGIN}/reset-password?token=" in mailer.sent[-1].text
    token = mailer.token_for("asha@example.com")

    done = anonymous.post("/auth/reset-password", json={"token": token, "password": "a different phrase"})
    assert done.status_code == 204
    assert client.get("/me").status_code == 401
    assert login(anonymous).status_code == 401
    assert login(anonymous, password="a different phrase").status_code == 200
    again = anonymous.post("/auth/reset-password", json={"token": token, "password": "a third phrase!!"})
    assert error_code(again) == "link_expired"


def test_a_verification_link_cannot_reset_a_password(anonymous, mailer):
    anonymous.post("/auth/signup", json=SIGNUP)
    token = mailer.token_for("asha@example.com")
    response = anonymous.post("/auth/reset-password", json={"token": token, "password": "a different phrase"})
    assert error_code(response) == "link_expired"


def test_forgot_password_is_silent_about_unknown_addresses(anonymous, mailer):
    response = anonymous.post("/auth/forgot-password", json={"email": "nobody@example.com"})
    assert response.status_code == 202
    assert mailer.sent == []


# --- account


def test_me_reports_usage_for_the_month(client):
    usage = client.get("/me").json()["usage"]
    assert usage["tailorings"] == {"used": 0, "limit": 5}
    assert usage["imports"] == {"used": 0, "limit": 10}
    assert usage["resets_at"].endswith("-01T00:00:00Z")


def test_user_can_change_their_name(client):
    assert client.patch("/me", json={"name": "Asha R"}).json()["user"]["name"] == "Asha R"
    assert client.get("/me").json()["user"]["name"] == "Asha R"


def test_deleting_the_account_needs_the_email_typed(client):
    wrong = client.request("DELETE", "/me", json={"confirm_email": "other@example.com"})
    assert error_code(wrong) == "validation_error"
    assert client.get("/me").status_code == 200

    assert client.request("DELETE", "/me", json={"confirm_email": "Asha@example.com"}).status_code == 204
    assert client.get("/me").status_code == 401


# --- request rules


def test_errors_have_one_shape(anonymous):
    response = anonymous.get("/me")
    assert set(response.json()["error"]) == {"code", "message", "request_id"}
    assert response.headers["x-request-id"] == response.json()["error"]["request_id"]


def test_bad_input_names_the_field(anonymous):
    response = anonymous.post("/auth/signup", json={**SIGNUP, "password": "short"})
    assert (response.status_code, error_code(response)) == (422, "validation_error")
    assert list(response.json()["error"]["fields"]) == ["password"]


def test_bad_input_is_not_echoed_back(anonymous):
    response = anonymous.post("/auth/signup", json={**SIGNUP, "password": "hunter2"})
    assert "hunter2" not in response.text


def test_unknown_fields_are_rejected(anonymous):
    response = anonymous.post("/auth/signup", json={**SIGNUP, "is_admin": True})
    assert list(response.json()["error"]["fields"]) == ["is_admin"]


def test_unknown_path_uses_the_error_shape(anonymous):
    assert error_code(anonymous.get("/nope")) == "not_found"


def test_changes_from_another_site_are_refused(client):
    response = client.patch("/me", json={"name": "Hacked"}, headers={"Origin": "https://evil.example"})
    assert (response.status_code, error_code(response)) == (403, "forbidden_origin")
    assert client.get("/me").json()["user"]["name"] == "Asha Rao"


def test_changes_marked_cross_site_without_an_origin_are_refused(people):
    client = people.sign_up()
    del client.headers["Origin"]
    response = client.patch("/me", json={"name": "Hacked"}, headers={"Sec-Fetch-Site": "cross-site"})
    assert error_code(response) == "forbidden_origin"


# --- production safety

PRODUCTION = {
    "env": "production",
    "ai_provider": "anthropic",
    "app_url": "https://example.com",
    "mail_mode": "smtp",
    "smtp_host": "mail.example.com",
}


def test_production_settings_are_accepted_when_safe(settings):
    assert Settings(_env_file=None, **(settings.model_dump() | PRODUCTION)).env == "production"


@pytest.mark.parametrize("change", [{"ai_provider": "fake"}, {"app_url": "http://example.com"}, {"mail_mode": "log"}])
def test_production_refuses_development_settings(settings, change):
    with pytest.raises(ValueError):
        Settings(_env_file=None, **(settings.model_dump() | PRODUCTION | change))


def test_production_cookie_is_https_only(settings, mailer, people):
    people.sign_up()
    context = build_context(settings.model_copy(update={"env": "production"}), mailer=mailer)
    try:
        with TestClient(create_app(context), base_url=BASE_URL) as secure:
            cookie = login(secure).headers["set-cookie"].lower()
        assert "secure" in cookie
    finally:
        context.close()


# --- Google sign-in


class FakeGoogle:
    """Stands in for Google's token endpoint, which needs real credentials."""

    def __init__(self, **claims):
        self.claims = {
            "iss": "https://accounts.google.com",
            "aud": "test-client",
            "sub": "google-123",
            "email": "asha@gmail.com",
            "email_verified": True,
            "name": "Asha Rao",
        } | claims
        self.codes = []

    def exchange(self, code, verifier, redirect_uri):
        self.codes.append(code)
        return self.claims


def google_round_trip(client, ctx, google, next_path="/dashboard"):
    ctx.google = google
    start = client.get("/auth/google/start", params={"next": next_path}, follow_redirects=False)
    query = parse_qs(urlparse(start.headers["location"]).query)
    google.claims.setdefault("nonce", query["nonce"][0])
    return client.get(
        "/auth/google/callback",
        params={"state": query["state"][0], "code": "abc"},
        follow_redirects=False,
    )


def test_google_sign_in_creates_an_account(anonymous, ctx):
    done = google_round_trip(anonymous, ctx, FakeGoogle(), "/resumes")
    assert done.headers["location"] == f"{ORIGIN}/resumes"
    user = anonymous.get("/me").json()["user"]
    assert (user["email"], user["has_password"]) == ("asha@gmail.com", False)


def test_google_sign_in_joins_an_existing_verified_account(people, anonymous, ctx):
    owner = people.sign_up("asha@gmail.com")
    google_round_trip(anonymous, ctx, FakeGoogle())
    assert anonymous.get("/me").json()["user"]["id"] == owner.get("/me").json()["user"]["id"]


def test_google_sign_in_drops_a_password_set_before_the_email_was_verified(anonymous, people, ctx):
    """Otherwise an attacker could sign up with the address first and keep a way in."""
    attacker = people.new_client()
    attacker.post("/auth/signup", json={**SIGNUP, "email": "asha@gmail.com", "password": "attacker password"})
    google_round_trip(anonymous, ctx, FakeGoogle())
    response = login(attacker, email="asha@gmail.com", password="attacker password")
    assert error_code(response) == "invalid_credentials"


@pytest.mark.parametrize(
    "claims",
    [{"email_verified": False}, {"aud": "someone-else"}, {"iss": "https://evil.example"}, {"nonce": "other"}],
)
def test_google_sign_in_rejects_untrusted_claims(anonymous, ctx, claims):
    done = google_round_trip(anonymous, ctx, FakeGoogle(**claims))
    assert done.headers["location"] == f"{ORIGIN}/login?error=google_failed"
    assert anonymous.get("/me").status_code == 401


def test_google_callback_without_our_state_is_rejected(anonymous, ctx):
    ctx.google = FakeGoogle()
    done = anonymous.get("/auth/google/callback", params={"state": "made-up", "code": "abc"}, follow_redirects=False)
    assert done.headers["location"] == f"{ORIGIN}/login?error=google_failed"
    assert ctx.google.codes == []


@pytest.mark.parametrize(
    "target", ["https://evil.example", "//evil.example", "/\\evil.example", "dashboard", "/a\r\nb"]
)
def test_google_next_only_allows_our_own_pages(anonymous, ctx, target):
    done = google_round_trip(anonymous, ctx, FakeGoogle(), target)
    assert done.headers["location"] == f"{ORIGIN}/dashboard"
