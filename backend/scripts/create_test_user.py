"""Make an account that can sign in at once, without the email step. For development and testing.

    python -m scripts.create_test_user tester@example.com
    python -m scripts.create_test_user tester@example.com --name "Test User" --password "a phrase you choose"

Running it again for the same email sets a new password and signs the account out everywhere.
"""

import argparse
import secrets

from app import accounts
from app.api.account_routes import SignupBody
from app.config import Settings
from app.context import AppContext, build_context


def create_test_user(ctx: AppContext, email: str, name: str, password: str | None = None) -> str:
    """Returns the password."""
    if ctx.settings.is_production:
        raise SystemExit("Test accounts cannot be made in production.")
    body = SignupBody(email=email, name=name, password=password or secrets.token_urlsafe(16))
    with ctx.sessions.begin() as db:
        user, token = accounts.sign_up(db, body.name, body.email, body.password)
        if token:
            accounts.verify_email(db, token, body.password)
        else:
            user.name = body.name
            accounts.reset_password(db, accounts.issue_reset_token(db, user), body.password)
    return body.password


def main() -> None:
    parser = argparse.ArgumentParser(description="Make an account that can sign in at once.")
    parser.add_argument("email")
    parser.add_argument("--name", default="Test User")
    parser.add_argument("--password", help="at least 10 characters; made up if left out")
    arguments = parser.parse_args()
    ctx = build_context(Settings())
    try:
        password = create_test_user(ctx, arguments.email, arguments.name, arguments.password)
    except ValueError as error:
        raise SystemExit(f"Not created: {error}") from error
    finally:
        ctx.close()
    print(f"Email:    {arguments.email.lower()}\nPassword: {password}")


if __name__ == "__main__":
    main()
