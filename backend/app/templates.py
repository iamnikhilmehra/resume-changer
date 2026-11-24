"""The templates that ship with the app. Each is a folder in app/builtin_templates."""

import json
import uuid
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Template

FOLDER = Path(__file__).resolve().parent / "builtin_templates"
_NAMESPACE = uuid.UUID("6f0d6f2e-9f0a-4f0e-9a57-6a3f1a1c8f11")


@dataclass(frozen=True)
class BuiltinTemplate:
    id: uuid.UUID
    slug: str
    name: str
    description: str
    author: str | None
    license: str | None
    source_url: str | None
    position: int
    folder: Path

    def source(self) -> str:
        return (self.folder / "template.tex").read_text(encoding="utf-8")

    @property
    def thumbnail(self) -> Path:
        return self.folder / "thumbnail.png"

    @property
    def preview(self) -> Path:
        return self.folder / "preview.pdf"


def _load(folder: Path) -> BuiltinTemplate:
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    return BuiltinTemplate(
        id=uuid.uuid5(_NAMESPACE, folder.name),
        slug=folder.name,
        name=meta["name"],
        description=meta["description"],
        author=meta.get("author"),
        license=meta.get("license"),
        source_url=meta.get("source_url"),
        position=meta["position"],
        folder=folder,
    )


BUILTIN: dict[str, BuiltinTemplate] = {f.parent.name: _load(f.parent) for f in sorted(FOLDER.glob("*/meta.json"))}
BY_ID: dict[uuid.UUID, BuiltinTemplate] = {t.id: t for t in BUILTIN.values()}


def sync_builtin(db: Session) -> None:
    """Make the database list match the folders. Safe to run from several processes at once."""
    for template in BUILTIN.values():
        values = {
            "kind": "builtin",
            "slug": template.slug,
            "name": template.name,
            "description": template.description,
            "author": template.author,
            "license": template.license,
            "source_url": template.source_url,
            "position": template.position,
        }
        db.execute(
            insert(Template)
            .values(id=template.id, **values)
            .on_conflict_do_update(index_elements=["id"], set_=values)
        )
