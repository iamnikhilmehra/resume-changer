"""Settings, read from environment variables that start with RC_ (or a .env file)."""

from pathlib import Path
from typing import Literal, Self
from urllib.parse import urlparse

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="RC_", env_file=BACKEND_DIR / ".env", extra="ignore")

    env: Literal["development", "test", "production"] = "development"
    database_url: str = "postgresql+psycopg://postgres@127.0.0.1:55440/resume_changer"
    storage_dir: Path = BACKEND_DIR / "var" / "storage"
    log_level: str = "INFO"

    # Where people open the app. /api/* is served from this same address.
    app_url: str = "http://localhost:3000"
    # Extra addresses allowed to make changes, such as the API docs page during development.
    extra_origins: list[str] = ["http://localhost:8000", "http://127.0.0.1:8000"]

    session_days: int = 30
    max_upload_bytes: int = 8 * 1024 * 1024
    monthly_tailorings: int = 5
    monthly_imports: int = 10

    mail_mode: Literal["log", "smtp"] = "log"
    mail_from: str = "Resume Changer <no-reply@localhost>"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: SecretStr = SecretStr("")

    google_client_id: str = ""
    google_client_secret: SecretStr = SecretStr("")

    # "fake" reads resumes with simple rules, needs no key and costs nothing. It is not for real users.
    ai_provider: Literal["fake", "anthropic"] = "fake"
    anthropic_api_key: SecretStr | None = None
    anthropic_model: str = "claude-opus-5-5"

    run_worker_in_api: bool = True
    worker_threads: int = 3

    # Leave empty to look on PATH and in the usual places.
    pdflatex_path: str = ""
    soffice_path: str = ""
    # LibreOffice opens files from strangers. Set this only where it has no network and no secrets.
    converter_is_isolated: bool = False

    @property
    def is_production(self) -> bool:
        return self.env == "production"

    @property
    def allowed_origins(self) -> set[str]:
        origins = {self.app_url} if self.is_production else {self.app_url, *self.extra_origins}
        return {f"{u.scheme}://{u.netloc}" for u in map(urlparse, origins)}

    @model_validator(mode="after")
    def _safe_in_production(self) -> Self:
        if not self.is_production:
            return self
        problems = []
        if self.ai_provider == "fake":
            problems.append("RC_AI_PROVIDER must not be 'fake'")
        if not self.app_url.startswith("https://"):
            problems.append("RC_APP_URL must start with https://")
        if self.mail_mode != "smtp" or not self.smtp_host:
            problems.append("RC_MAIL_MODE must be 'smtp', with RC_SMTP_HOST set")
        if problems:
            raise ValueError("Not safe for production: " + "; ".join(problems))
        return self
