import os
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text

from app import security
from app.config import Settings
from app.context import AppContext, build_context, build_engine
from app.main import create_app

ROOT = Path(__file__).resolve().parent.parent
DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://postgres@127.0.0.1:55440/resume_changer_test"
)
ORIGIN = "http://localhost:3000"
BASE_URL = f"{ORIGIN}/api/v1"
PASSWORD = "correct horse battery"

# Real hashing, with the cost turned down so hundreds of sign-ups stay quick.
security._hasher = PasswordHasher(time_cost=1, memory_cost=64, parallelism=1)
security._DUMMY_HASH = security._hasher.hash("no account uses this password")


@dataclass
class Mail:
    to: str
    subject: str
    text: str


@dataclass
class MemoryMailer:
    """Stands in for the mail server: keeps what would have been sent."""

    sent: list[Mail] = field(default_factory=list)

    def send(self, to: str, subject: str, text: str) -> None:
        self.sent.append(Mail(to, subject, text))

    def token_for(self, to: str) -> str:
        mail = [m for m in self.sent if m.to == to][-1]
        match = re.search(r"token=([\w-]+)", mail.text)
        assert match, mail.text
        return match[1]


@pytest.fixture(scope="session")
def migrated_database() -> str:
    engine = create_engine(DATABASE_URL)
    with engine.begin() as connection:
        connection.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    engine.dispose()
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", DATABASE_URL)
    command.upgrade(config, "head")
    return DATABASE_URL


@pytest.fixture(scope="session")
def engine(migrated_database: str) -> Iterator[Engine]:
    """One connection pool for the whole run; connecting is slow on Windows."""
    shared = build_engine(migrated_database)
    yield shared
    shared.dispose()


@pytest.fixture
def settings(migrated_database: str, tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        env="test",
        database_url=migrated_database,
        app_url=ORIGIN,
        storage_dir=tmp_path / "storage",
        ai_provider="fake",
        run_worker_in_api=False,
        google_client_id="test-client",
        google_client_secret="test-secret",
    )


@pytest.fixture
def mailer() -> MemoryMailer:
    return MemoryMailer()


@pytest.fixture
def ctx(settings: Settings, mailer: MemoryMailer, engine: Engine) -> AppContext:
    context = build_context(settings, mailer=mailer, engine=engine)
    with context.engine.begin() as connection:
        # Everything a person owns goes with them. Much faster than TRUNCATE on Windows.
        connection.execute(text("DELETE FROM users"))
        connection.execute(text("DELETE FROM rate_limits"))
    context.prepare()
    return context


@pytest.fixture
def app(ctx: AppContext):
    return create_app(ctx)


@pytest.fixture
def anonymous(app) -> Iterator[TestClient]:
    with TestClient(app, base_url=BASE_URL, headers={"Origin": ORIGIN}) as client:
        yield client


class People:
    """Creates signed-in users through the real sign-up flow."""

    def __init__(self, app, mailer: MemoryMailer):
        self._app, self._mailer, self._clients = app, mailer, []

    def new_client(self, **kwargs) -> TestClient:
        client = TestClient(self._app, base_url=BASE_URL, headers={"Origin": ORIGIN}, **kwargs)
        self._clients.append(client)
        return client

    def sign_up(self, email: str = "asha@example.com", name: str = "Asha Rao") -> TestClient:
        client = self.new_client()
        response = client.post("/auth/signup", json={"name": name, "email": email, "password": PASSWORD})
        assert response.status_code == 202, response.text
        response = client.post(
            "/auth/verify-email", json={"token": self._mailer.token_for(email), "password": PASSWORD}
        )
        assert response.status_code == 200, response.text
        return client

    def close(self) -> None:
        for client in self._clients:
            client.close()


@pytest.fixture
def people(app, mailer) -> Iterator[People]:
    helper = People(app, mailer)
    yield helper
    helper.close()


@pytest.fixture
def client(people: People) -> TestClient:
    return people.sign_up()


def error_code(response) -> str:
    return response.json()["error"]["code"]
