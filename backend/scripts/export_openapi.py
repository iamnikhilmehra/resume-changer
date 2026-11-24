"""Save the API description, so the frontend can make its types without running the backend.

    python -m scripts.export_openapi

Run it after changing an endpoint. A test fails if it is forgotten.
"""

import json
from pathlib import Path

from app.config import Settings
from app.context import build_context
from app.main import create_app

OPENAPI_FILE = Path(__file__).resolve().parent.parent.parent / "docs" / "openapi.json"


def openapi_text() -> str:
    ctx = build_context(Settings(_env_file=None, env="test"))
    try:
        return json.dumps(create_app(ctx).openapi(), indent=2, ensure_ascii=False) + "\n"
    finally:
        ctx.close()


if __name__ == "__main__":
    OPENAPI_FILE.write_text(openapi_text(), encoding="utf-8", newline="\n")
    print(f"Saved {OPENAPI_FILE.name}")
