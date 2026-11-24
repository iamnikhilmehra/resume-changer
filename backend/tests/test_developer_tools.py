"""Helpers for the people who build against the API."""

import json
from pathlib import Path

import pytest

from scripts.create_test_user import create_test_user
from scripts.export_openapi import OPENAPI_FILE, openapi_text
from tests.conftest import PASSWORD, error_code
from tests.test_accounts import SIGNUP, login

# --- confirmed accounts for testing


def test_a_test_user_can_sign_in_at_once(anonymous, ctx):
    create_test_user(ctx, "tester@example.com", "Test User", PASSWORD)
    assert login(anonymous, email="tester@example.com").status_code == 200
    assert anonymous.get("/me").json()["user"]["name"] == "Test User"


def test_without_a_password_a_strong_one_is_made_up(anonymous, ctx):
    first = create_test_user(ctx, "one@example.com", "One")
    second = create_test_user(ctx, "two@example.com", "Two")
    assert len(first) >= 16 and first != second
    assert login(anonymous, email="one@example.com", password=first).status_code == 200


def test_making_the_same_user_again_resets_it(people, ctx):
    create_test_user(ctx, "tester@example.com", "Test User", "the first phrase")
    signed_in = people.new_client()
    login(signed_in, email="tester@example.com", password="the first phrase")
    create_test_user(ctx, "Tester@Example.com", "Test User", "the second phrase")

    assert signed_in.get("/me").status_code == 401
    other = people.new_client()
    assert error_code(login(other, email="tester@example.com", password="the first phrase")) == "invalid_credentials"
    assert login(other, email="tester@example.com", password="the second phrase").status_code == 200


def test_an_unconfirmed_sign_up_does_not_survive(anonymous, ctx, mailer):
    anonymous.post("/auth/signup", json={**SIGNUP, "password": "someone elses phrase"})
    create_test_user(ctx, SIGNUP["email"], "Test User", PASSWORD)
    body = {"token": mailer.token_for(SIGNUP["email"]), "password": "someone elses phrase"}
    assert error_code(anonymous.post("/auth/verify-email", json=body)) == "link_expired"


@pytest.mark.parametrize(
    ("email", "name", "password"),
    [("not an email", "Name", PASSWORD), ("a@example.com", "http://x", PASSWORD), ("a@example.com", "Name", "short")],
)
def test_the_usual_rules_apply(ctx, email, name, password):
    with pytest.raises(ValueError):
        create_test_user(ctx, email, name, password)


def test_production_refuses(ctx):
    ctx.settings.env = "production"
    with pytest.raises(SystemExit):
        create_test_user(ctx, "tester@example.com", "Test User", PASSWORD)


# --- the API description


def test_the_saved_api_description_is_up_to_date():
    """If this fails, run: python -m scripts.export_openapi"""
    assert json.loads(Path(OPENAPI_FILE).read_text(encoding="utf-8")) == json.loads(openapi_text())


def test_the_saved_api_description_describes_the_api():
    described = json.loads(openapi_text())
    assert described["paths"]["/api/v1/auth/verify-email"]["post"]
    assert "localhost" not in openapi_text() and "55440" not in openapi_text()
