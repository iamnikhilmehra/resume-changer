"""Turning Word files into PDF, and old .doc files into .docx, with LibreOffice.

Uploaded files are untrusted, so in production LibreOffice must run where it has no network and no secrets.
(Microsoft Word was tried as a fallback on Windows. It hung without an answer and left processes behind.)
"""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Protocol

USUAL_PLACES = (
    "C:/Program Files/LibreOffice/program/soffice.exe",
    "/usr/bin/soffice",
    "/Applications/LibreOffice.app/Contents/MacOS/soffice",
)


class ConvertError(Exception):
    pass


class Converter(Protocol):
    def convert(self, data: bytes, source: str, target: str) -> bytes:
        """From 'doc' or 'docx' to 'docx' or 'pdf'."""
        ...


class LibreOffice:
    def __init__(self, program: str, timeout: float = 60):
        self._program, self._timeout = program, timeout

    def environment(self) -> dict[str, str]:
        return {
            name: value for name, value in os.environ.items() if not name.upper().startswith(("RC_", "ANTHROPIC"))
        }

    def convert(self, data: bytes, source: str, target: str) -> bytes:
        with tempfile.TemporaryDirectory(prefix="rc-office-", ignore_cleanup_errors=True) as name:
            folder = Path(name)
            (folder / f"in.{source}").write_bytes(data)
            (folder / "out").mkdir()
            profile = (folder / "profile").as_uri()  # its own profile, so conversions can run side by side
            command = [
                self._program,
                f"-env:UserInstallation={profile}",
                "--headless",
                "--norestore",
                "--convert-to",
                target,
                "--outdir",
                "out",
                f"in.{source}",
            ]
            try:
                subprocess.run(  # noqa: S603
                    command,
                    cwd=folder,
                    env=self.environment(),
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=self._timeout,
                    check=True,
                )
            except (subprocess.TimeoutExpired, subprocess.CalledProcessError, OSError) as error:
                raise ConvertError("LibreOffice could not convert the file") from error
            made = folder / "out" / f"in.{target}"
            if not made.exists():
                raise ConvertError("LibreOffice did not make the file")
            return made.read_bytes()


def find_converter(configured: str) -> Converter | None:
    program = configured or shutil.which("soffice") or next((p for p in USUAL_PLACES if Path(p).exists()), "")
    return LibreOffice(program) if program else None
