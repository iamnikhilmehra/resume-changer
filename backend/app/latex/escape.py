"""Turn any text into LaTeX that prints that text and can do nothing else."""

import unicodedata
from dataclasses import dataclass, field
from urllib.parse import quote

SPECIAL = {
    "\\": r"\textbackslash{}",
    "{": r"\{",
    "}": r"\}",
    "$": r"\$",
    "&": r"\&",
    "#": r"\#",
    "%": r"\%",
    "_": r"\_",
    "^": r"\textasciicircum{}",
    "~": r"\textasciitilde{}",
    "`": r"\textasciigrave{}",
    '"': r"\textquotedbl{}",
    "<": r"\textless{}",
    ">": r"\textgreater{}",
    "|": r"\textbar{}",
}

MATH = {
    "≥": r"\geq", "≤": r"\leq", "≠": r"\neq", "≈": r"\approx", "∞": r"\infty", "−": "-", "√": r"\surd",
    "∑": r"\sum", "∆": r"\Delta", "Δ": r"\Delta", "α": r"\alpha", "β": r"\beta", "γ": r"\gamma",
    "δ": r"\delta", "ε": r"\epsilon", "θ": r"\theta", "λ": r"\lambda", "π": r"\pi", "σ": r"\sigma",
    "φ": r"\phi", "ω": r"\omega", "Σ": r"\Sigma", "Ω": r"\Omega", "⇒": r"\Rightarrow", "↔": r"\leftrightarrow",
}  # fmt: skip

# Written another way, with nothing lost.
SAME_MEANING = {
    "₹": "Rs ", "μ": "µ", "‑": "-", "­": "", "﻿": "", "​": "", "‌": "", "‍": "", "⁠": "",
    "●": "•", "▪": "•", "■": "•", "◦": "•", "○": "•", "‣": "•", "∙": "•", "⁃": "•", "➢": "•", "➤": "•",
    "✓": "•", "✔": "•", "★": "*", "☆": "*", "→": "→", "➔": "→", "➜": "→", "⟶": "→",
}  # fmt: skip

# Measured: what pdfLaTeX prints with T1 Latin Modern and textcomp.
_PRINTABLE_RANGES = (
    "00A1-0125 0128-0137 0139-013E 0141-0148 014A-0165 0168-017E 0192 01C4-01D4 01E2-01E3 01E6-01EB 01F0 "
    "01F4-01F5 0218-021B 0232-0233 0237 1E02-1E03 1E0D 1E1E-1E21 1E25 1E30-1E31 1E37 1E43 1E45 1E47 1E5B "
    "1E63 1E6D 1E8E-1E91 1E9E 1EF2-1EF3 2010-2016 2018-201A 201C-201E 2020-2022 2026 2030-2031 2039-203B "
    "203D 2044 204E 2052 20A1 20A4 20A6 20A9 20AB-20AC 20B1 2103 2116-2117 211E 2120 2122 2126-2127 212E "
    "2190-2193"
)


def _expand(ranges: str) -> frozenset[str]:
    found: set[str] = set()
    for item in ranges.split():
        first, _, last = item.partition("-")
        found.update(map(chr, range(int(first, 16), int(last or first, 16) + 1)))
    return frozenset(found)


PRINTABLE = _expand(_PRINTABLE_RANGES)


@dataclass(frozen=True)
class Escaped:
    latex: str
    replaced: frozenset[str] = field(default_factory=frozenset)


def _is_ready(character: str) -> bool:
    return " " <= character <= "~" or character in PRINTABLE or character in MATH


def _normalise(text: str) -> tuple[str, set[str]]:
    """Reduce text to characters we can print. Returns what had to be given up."""
    out: list[str] = []
    lost: set[str] = set()
    for character in unicodedata.normalize("NFC", text):
        if character.isspace() or unicodedata.category(character) in ("Zs", "Zl", "Zp"):
            out.append(" ")
        elif character in SAME_MEANING:
            out.append(SAME_MEANING[character])
        elif _is_ready(character):
            out.append(character)
        elif unicodedata.category(character) in ("Cc", "Cf", "Mn"):
            continue  # invisible, or a mark we cannot place
        else:
            parts = unicodedata.normalize("NFKD", character)
            simple = "".join(c for c in parts if unicodedata.category(c) != "Mn")
            if simple and all(map(_is_ready, simple)):
                out.append(simple)
                if unicodedata.normalize("NFKC", character) != simple:
                    lost.add(character)
            else:
                out.append("?")
                lost.add(character)
    return "".join(out), lost


def escape(text: str) -> Escaped:
    simple, lost = _normalise(text)
    out: list[str] = []
    for index, character in enumerate(simple):
        following = simple[index + 1 : index + 2]
        if character in SPECIAL:
            out.append(SPECIAL[character])
        elif character in MATH:
            out.append(rf"\ensuremath{{{MATH[character]}}}")
        elif character in "-,'" and following == character:
            out.append(character + "{}")  # otherwise LaTeX joins them into a dash or a quote
        else:
            out.append(character)
    return Escaped("".join(out), frozenset(lost))


def escape_url(url: str) -> str:
    """For the \\weblink command in the templates. Brackets would end the PDF string, so they are encoded."""
    safe = quote(url, safe="/:?&=#%@+,;.!*'_-")
    return safe.replace("%", r"\pct ").replace("#", r"\hash ")
