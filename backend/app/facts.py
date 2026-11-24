"""Spotting facts in new text that the user never wrote.

These are plain rules, not AI, so the same text always gives the same answer. They lean towards flagging: a
flag only asks the user to confirm.
"""

import re
import unicodedata
from dataclasses import dataclass

UNITS = {
    "k": 1_000, "thousand": 1_000, "lakh": 100_000, "lakhs": 100_000, "m": 1_000_000, "million": 1_000_000,
    "cr": 10_000_000, "crore": 10_000_000, "crores": 10_000_000, "b": 1_000_000_000, "bn": 1_000_000_000,
    "billion": 1_000_000_000,
}  # fmt: skip
WORDS = {
    "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "hundred": 100,
}  # fmt: skip
_NUMBER = re.compile(
    r"(?<![\w.])(\d[\d,]*(?:\.\d+)?)(?:\s?(%|percent\b|thousand\b|lakhs?\b|million\b|crores?\b|billion\b"
    r"|cr\b|bn\b|[xkmb]\b))?",
    re.IGNORECASE,
)
_WORD_NUMBER = re.compile(r"\b(" + "|".join(WORDS) + r")\b", re.IGNORECASE)
_TERM = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:[.+#/&-][A-Za-z0-9]+|[+#]+)*")

CLAIMS = {
    "led": r"led|lead|leads|leading|leader",
    "managed": r"manag\w+",
    "owned": r"own|owns|owned|owning|owner\w*",
    "architected": r"architect\w*",
    "founded": r"found|founds|founded|founding|founder\w*|co-?found\w*",
    "mentored": r"mentor\w*",
    "spearheaded": r"spearhead\w*",
    "directed": r"direct|directs|directed|directing|director\w*",
    "headed": r"head|heads|headed|heading",
    "supervised": r"supervis\w+",
    "coached": r"coach\w*",
}


@dataclass(frozen=True)
class NewFact:
    code: str
    text: str


def _clean(text: str) -> str:
    return unicodedata.normalize("NFKC", text)


def _value(number: str, unit: str | None) -> tuple[float, str]:
    amount, unit = float(number.replace(",", "")), (unit or "").lower()
    if unit in ("%", "percent"):
        return amount, "%"
    if unit == "x":
        return amount, "x"
    return amount * UNITS.get(unit, 1), ""


def _numbers(text: str) -> list[tuple[str, tuple[float, str]]]:
    found = [(m.start(), m[0].strip(), _value(m[1], m[2])) for m in _NUMBER.finditer(text)]
    found += [(m.start(), m[0], (float(WORDS[m[1].lower()]), "")) for m in _WORD_NUMBER.finditer(text)]
    return [(shown, value) for _, shown, value in sorted(found)]


def new_numbers(after: str, known: str) -> list[NewFact]:
    seen = {value for _, value in _numbers(_clean(known))}
    facts = []
    for shown, value in _numbers(_clean(after)):
        if value not in seen:
            seen.add(value)
            facts.append(NewFact("new_number", shown))
    return facts


def _stem(word: str) -> str:
    word = word.lower()
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def _known_terms(text: str) -> set[str]:
    found: set[str] = set()
    for match in _TERM.finditer(text):
        found.add(_stem(match[0]))
        found.update(_stem(part) for part in re.split(r"[/&-]", match[0]) if part)
    return found


def _looks_like_a_name(word: str) -> bool:
    return any(c.isupper() for c in word[1:]) or any(c.isdigit() or c in "+#." for c in word)


def new_terms(after: str, known: str, keywords: list[str]) -> list[NewFact]:
    """Tools, products, companies: words that look like names, or that the job asks for by name."""
    after, terms = _clean(after), _known_terms(_clean(known))
    wanted = {_stem(match[0]) for keyword in keywords for match in _TERM.finditer(keyword)}
    facts: list[NewFact] = []
    matches = list(_TERM.finditer(after))
    index = 0
    while index < len(matches):
        match = matches[index]
        word, start, end = match[0], match.start(), match.end()
        starts_sentence = re.search(r"(^|[.!?:]\s+)\W*$", after[:start]) is not None
        is_title = word[0].isupper() and not starts_sentence
        group = [word]
        if is_title and word[1:].islower():
            # "Google Cloud" is one name.
            while index + 1 < len(matches):
                following = matches[index + 1]
                if after[end : following.start()] != " " or not re.fullmatch(r"[A-Z][a-z]+", following[0]):
                    break
                group.append(following[0])
                end, index = following.end(), index + 1
        candidate = is_title or _looks_like_a_name(word) or _stem(word) in wanted
        if candidate and any(_stem(part) not in terms for part in group):
            facts.append(NewFact("new_skill", after[start:end]))
            terms.update(_stem(part) for part in group)
        index += 1
    return facts


def bigger_claims(after: str, before: str) -> list[NewFact]:
    facts = []
    for verb, forms in CLAIMS.items():
        match = re.search(rf"\b{verb}\b", _clean(after), re.IGNORECASE)
        if match and not re.search(rf"\b(?:{forms})\b", _clean(before), re.IGNORECASE):
            facts.append(NewFact("new_claim", match[0]))
    return facts
