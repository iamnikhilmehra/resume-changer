"""Run LaTeX.

LocalCompiler is only for documents we wrote ourselves, filled with escaped text (see escape.py). LaTeX that
a user uploads can read files on this machine, so it must only ever run in an isolated container.
"""

import os
import shutil
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Protocol

# What LaTeX needs to find its own files. Nothing else from our environment is passed on.
_KEEP = (
    "PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "APPDATA", "LOCALAPPDATA", "USERPROFILE", "PROGRAMDATA",
    "COMSPEC", "HOME", "LANG",
)  # fmt: skip


class CompileError(Exception):
    def __init__(self, reason: str, log: str = ""):
        super().__init__(reason)
        self.log = log


class Compiler(Protocol):
    def compile(self, latex: str) -> bytes: ...


def find_pdflatex(configured: str) -> str:
    return configured or shutil.which("pdflatex") or ""


@lru_cache
def _is_miktex(program: str) -> bool:
    done = subprocess.run(  # noqa: S603
        [program, "--version"], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL
    )
    return "MiKTeX" in done.stdout


class LocalCompiler:
    def __init__(self, program: str, timeout: float = 30):
        self._program, self._timeout = program, timeout

    def environment(self) -> dict[str, str]:
        kept = {name: value for name, value in os.environ.items() if name.upper() in _KEEP}
        return kept | {"openin_any": "p", "openout_any": "p", "shell_escape": "f"}

    def _command(self) -> list[str]:
        safety = ["-disable-write18", "-disable-installer"] if _is_miktex(self._program) else ["-no-shell-escape"]
        return [self._program, *safety, "-interaction=nonstopmode", "-halt-on-error", "resume.tex"]

    def compile(self, latex: str) -> bytes:
        with tempfile.TemporaryDirectory(prefix="rc-latex-", ignore_cleanup_errors=True) as name:
            folder = Path(name)
            (folder / "resume.tex").write_text(latex, encoding="utf-8")
            try:
                subprocess.run(  # noqa: S603
                    self._command(),
                    cwd=folder,
                    env=self.environment(),
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=self._timeout,
                    check=True,
                )
            except subprocess.TimeoutExpired as error:
                raise CompileError("LaTeX took too long") from error
            except subprocess.CalledProcessError as error:
                log = folder / "resume.log"
                tail = log.read_text(encoding="utf-8", errors="replace")[-3000:] if log.exists() else ""
                raise CompileError("LaTeX could not make the PDF", tail) from error
            return (folder / "resume.pdf").read_bytes()
