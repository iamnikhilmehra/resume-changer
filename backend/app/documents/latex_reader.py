"""Reading the words of a resume written in LaTeX. The LaTeX is treated as text and never run."""

import io
import posixpath
import re
import zipfile
from dataclasses import dataclass

MAX_TEX = 1024 * 1024
PREFERRED = ("main.tex", "resume.tex", "cv.tex")
_INCLUDE = re.compile(r"\\(?:input|include|subfile)\s*\{([^{}]*)\}")
# Characters LaTeX writes with a backslash, kept safe while commands are removed.
_ESCAPED = {f"\\{c}": chr(0xE000 + n) for n, c in enumerate("%&$#_{}")}


class UnreadableLatex(Exception):
    pass


@dataclass(frozen=True)
class LatexText:
    source: str  # the document body, without comments and settings
    plain: str  # only the words


def decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _without_comments(text: str) -> str:
    return re.sub(r"(?<!\\)%.*", "", text)


def _body(text: str) -> str:
    found = re.search(r"\\begin\{document\}(.*?)(?:\\end\{document\}|\Z)", text, re.DOTALL)
    return found[1] if found else text


def _plain(text: str) -> str:
    text = text.replace("\\\\", "\n")
    for written, stand_in in _ESCAPED.items():
        text = text.replace(written, stand_in)
    text = re.sub(r"\\href\s*\{[^{}]*\}", " ", text)
    text = re.sub(r"\\(?:vspace|hspace|setlength|addtolength|fontsize|color|includegraphics|label|url|vskip)"
                  r"\*?(?:\[[^\]]*\])?(?:\{[^{}]*\})+", " ", text)  # fmt: skip
    text = re.sub(r"\\textcolor\s*\{[^{}]*\}", " ", text)
    text = re.sub(r"\\begin\{[^}]*\}\s*(?:\[[^\]]*\])?(?:\{[^{}]*\})*|\\end\{[^}]*\}", "\n", text)
    text = re.sub(r"\\item\b(?:\[[^\]]*\])?", "\n", text)
    # A command's arguments are separate pieces, unless the next one starts with punctuation.
    text = re.sub(r"\}\s*\{(?=\s*[:;,.)])", "", text)
    text = re.sub(r"\}\s*\{", "\n", text)
    text = re.sub(r"\\[a-zA-Z@]+\*?(?:\[[^\]]*\])?|\\.", " ", text)
    text = re.sub(r"[{}$]", "", text).replace("~", " ")
    text = text.replace("---", "—").replace("--", "–").replace("``", "“").replace("''", "”")
    for written, stand_in in _ESCAPED.items():
        text = text.replace(stand_in, written[1])
    lines = (re.sub(r"\s+", " ", line).strip() for line in text.split("\n"))
    return "\n".join(line for line in lines if line)


def read_tex(data: bytes | str) -> LatexText:
    text = decode(data) if isinstance(data, bytes) else data
    body = _body(_without_comments(text))
    return LatexText(source=body.strip(), plain=_plain(body))


class _Archive:
    def __init__(self, archive: zipfile.ZipFile):
        self._archive = archive
        self.names = {posixpath.normpath(i.filename): i for i in archive.infolist() if not i.is_dir()}

    def text(self, name: str) -> str:
        info = self.names[name]
        return _without_comments(decode(self._archive.read(info))) if info.file_size <= MAX_TEX else ""

    def main(self) -> str | None:
        candidates = [n for n in self.names if n.lower().endswith(".tex") and "\\documentclass" in self.text(n)]
        if not candidates:
            return None

        def rank(name: str) -> tuple[int, bool, int]:
            base = posixpath.basename(name).lower()
            return name.count("/"), base not in PREFERRED, len(name)

        return min(candidates, key=rank)

    def expand(self, name: str, folder: str, seen: frozenset[str]) -> str:
        """The file with the files it includes. Only names that are really in the zip are followed."""

        def include(match: re.Match[str]) -> str:
            path = posixpath.normpath(posixpath.join(folder, match[1].strip()))
            for wanted in (path, f"{path}.tex"):
                if wanted in self.names and wanted not in seen and len(seen) < 30:
                    return self.expand(wanted, folder, seen | {wanted})
            return " "

        return _INCLUDE.sub(include, self.text(name))


def read_zip(data: bytes) -> LatexText:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            files = _Archive(archive)
            main = files.main()
            if main is None:
                raise UnreadableLatex("There is no LaTeX document in this zip.")
            text = files.expand(main, posixpath.dirname(main), frozenset({main}))
    except (zipfile.BadZipFile, NotImplementedError, OSError, RuntimeError) as error:
        raise UnreadableLatex("The zip is damaged.") from error
    if len(text) > 2 * MAX_TEX:
        raise UnreadableLatex("The LaTeX in this zip is too long.")
    return read_tex(text)


def has_document(data: bytes) -> bool:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return _Archive(archive).main() is not None
