"""Everything the API and the worker share, built once from the settings."""

from dataclasses import dataclass

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.ai.base import AI
from app.ai.fake import FakeAI
from app.config import Settings
from app.documents.convert import Converter, find_converter
from app.google import Google, GoogleClient
from app.latex.compile import Compiler, LocalCompiler, find_pdflatex
from app.mail import Mailer, build_mailer
from app.security import RateLimiter
from app.storage import LocalStorage, Storage
from app.templates import sync_builtin


@dataclass
class AppContext:
    settings: Settings
    engine: Engine
    sessions: sessionmaker[Session]
    limiter: RateLimiter
    mailer: Mailer
    google: Google | None
    storage: Storage
    compiler: Compiler | None
    converter: Converter | None
    ai: AI

    def prepare(self) -> None:
        """Work that must happen once before serving requests."""
        with self.sessions.begin() as db:
            sync_builtin(db)

    def close(self) -> None:
        self.engine.dispose()


def build_ai(settings: Settings) -> AI:
    if settings.ai_provider == "anthropic":
        from app.ai.claude import ClaudeAI

        key = settings.anthropic_api_key
        return ClaudeAI(settings.anthropic_model, key.get_secret_value() if key else None)
    return FakeAI()


def build_engine(database_url: str) -> Engine:
    return create_engine(
        database_url,
        pool_pre_ping=True,
        pool_size=10,
        connect_args={"options": "-c timezone=utc -c statement_timeout=30000"},
    )


def build_context(settings: Settings, *, mailer: Mailer | None = None, engine: Engine | None = None) -> AppContext:
    engine = engine or build_engine(settings.database_url)
    pdflatex = find_pdflatex(settings.pdflatex_path)
    google = (
        GoogleClient(settings.google_client_id, settings.google_client_secret.get_secret_value())
        if settings.google_client_id
        else None
    )
    return AppContext(
        settings=settings,
        engine=engine,
        sessions=sessionmaker(engine, expire_on_commit=False),
        limiter=RateLimiter(engine),
        mailer=mailer or build_mailer(settings),
        google=google,
        storage=LocalStorage(settings.storage_dir),
        compiler=LocalCompiler(pdflatex) if pdflatex else None,
        converter=find_converter(settings.soffice_path),
        ai=build_ai(settings),
    )
