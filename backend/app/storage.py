"""Where uploaded and finished files are kept."""

import shutil
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from sqlalchemy.orm import Session

from app.models import File


class Storage(Protocol):
    def put(self, key: str, data: bytes) -> None: ...
    def get(self, key: str) -> bytes: ...
    def delete(self, key: str) -> None: ...
    def delete_folder(self, prefix: str) -> None: ...
    def keys_older_than(self, moment: datetime) -> Iterator[str]: ...


class LocalStorage:
    """A folder on disk. Keys are made by us, never taken from users."""

    def __init__(self, root: Path):
        self._root = root.resolve()

    def _path(self, key: str) -> Path:
        # Checked as text. Resolving a path on disk gives wrong answers while its folders are being made.
        parts = key.split("/")
        if any(part in ("", ".", "..") for part in parts) or any(c in key for c in (chr(92), ":", chr(0))):
            raise ValueError("The key leaves the storage folder")
        return self._root.joinpath(*parts)

    def put(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Written under another name first, so a reader never sees half a file.
        partial = path.with_name(f"{path.name}.{uuid.uuid4().hex}.partial")
        partial.write_bytes(data)
        partial.replace(path)

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    def delete_folder(self, prefix: str) -> None:
        shutil.rmtree(self._path(prefix), ignore_errors=True)

    def keys_older_than(self, moment: datetime) -> Iterator[str]:
        for path in self._root.rglob("*"):
            if path.is_file() and datetime.fromtimestamp(path.stat().st_mtime, UTC) < moment:
                yield path.relative_to(self._root).as_posix()


def user_folder(user_id: uuid.UUID) -> str:
    return f"users/{user_id}"


def save_file(db: Session, storage: Storage, user_id: uuid.UUID, data: bytes, filename: str, media_type: str) -> File:
    file = File(
        id=uuid.uuid4(),
        user_id=user_id,
        storage_key="",
        media_type=media_type,
        filename=filename,
        size_bytes=len(data),
    )
    file.storage_key = f"{user_folder(user_id)}/{file.id}"
    storage.put(file.storage_key, data)
    db.add(file)
    db.flush()
    return file


def file_url(file_id: uuid.UUID | None) -> str | None:
    return f"/api/v1/files/{file_id}" if file_id else None
