import random

import pytest
from pydantic import ValidationError

from app.content import inline
from app.content.inline import Span
from app.content.models import ResumeContent
from tests.samples import sample, uid


def check(content):
    return ResumeContent.model_validate(content)


def rejected(content) -> str:
    with pytest.raises(ValidationError) as caught:
        check(content)
    return str(caught.value)


def test_the_sample_from_the_guide_is_valid_and_keeps_its_shape():
    assert check(sample()).model_dump(mode="json") == sample()


def test_repeated_ids_are_rejected():
    content = sample()
    content["sections"][1]["entries"][0]["bullets"][1]["id"] = uid("b1")
    assert "used more than once" in rejected(content)


@pytest.mark.parametrize("url", ["javascript:alert(1)", "data:text/html,x", "//evil.example", "https://a b"])
def test_unsafe_links_are_rejected(url):
    content = sample()
    content["basics"]["links"][0]["url"] = url
    assert "links" in rejected(content)


@pytest.mark.parametrize("url", ["https://example.com/a?b=c", "http://example.com", "mailto:a@example.com"])
def test_normal_links_are_accepted(url):
    content = sample()
    content["basics"]["links"][0]["url"] = url
    check(content)


@pytest.mark.parametrize("value", ["2024-13", "24", "2024-6", "June 2024", "2024-06-01"])
def test_dates_must_be_a_year_or_a_year_and_month(value):
    content = sample()
    content["sections"][1]["entries"][0]["start_date"] = value
    assert "start_date" in rejected(content)


def test_a_current_job_cannot_have_an_end_date():
    content = sample()
    content["sections"][1]["entries"][0]["end_date"] = "2024"
    assert "end_date" in rejected(content)


def test_a_section_cannot_borrow_fields_from_another_kind():
    content = sample()
    content["sections"][0]["entries"] = []
    assert "entries" in rejected(content)


def test_limits_are_enforced():
    content = sample()
    content["sections"][1]["entries"][0]["bullets"] = [
        {"id": uid(f"x{i}"), "text": "Did a thing", "hidden": False} for i in range(21)
    ]
    assert "bullets" in rejected(content)
    content = sample()
    content["sections"][1]["entries"][0]["bullets"][0]["text"] = "x" * 601
    assert "text" in rejected(content)


def test_invisible_control_characters_are_replaced():
    """A null character cannot be stored in the database and breaks PDF making."""
    content = sample()
    content["sections"][1]["entries"][0]["bullets"][1]["text"] = "Worked\x00on\x0bdatabases"
    bullet = check(content).sections[1].entries[0].bullets[1]
    assert bullet.text == "Worked on databases"


# --- inline marks


@pytest.mark.parametrize(
    ("text", "spans"),
    [
        ("plain", [Span("plain")]),
        ("a **b** c", [Span("a "), Span("b", bold=True), Span(" c")]),
        ("a *b* c", [Span("a "), Span("b", italic=True), Span(" c")]),
        ("***b***", [Span("b", bold=True, italic=True)]),
        ("**a *b* c**", [Span("a ", bold=True), Span("b", bold=True, italic=True), Span(" c", bold=True)]),
        ("[site](https://x.example)", [Span("site", href="https://x.example")]),
        ("**[site](https://x.example)**", [Span("site", bold=True, href="https://x.example")]),
        (r"4\* rated", [Span("4* rated")]),
        ("4* rated", [Span("4* rated")]),
        ("2 * 3 * 4", [Span("2 * 3 * 4")]),
        ("**open", [Span("**open")]),
        ("[x](javascript:alert)", [Span("[x](javascript:alert)")]),
        ("[only brackets]", [Span("[only brackets]")]),
        ("", []),
    ],
)
def test_inline_marks(text, spans):
    assert inline.parse(text) == spans


def test_escaped_text_always_reads_back_as_itself():
    rng = random.Random(7)
    for _ in range(3000):
        raw = "".join(rng.choice(r"ab *[]()\h:/.") for _ in range(rng.randint(0, 14)))
        assert inline.plain(inline.escape(raw)) == raw, raw


def test_writing_spans_back_gives_the_same_spans():
    rng = random.Random(11)
    for _ in range(2000):
        spans = []
        for _ in range(rng.randint(1, 4)):
            word = "".join(rng.choice("ab*[ ") for _ in range(rng.randint(1, 4))).strip() or "x"
            spans.append(Span(word, bold=rng.random() < 0.4, italic=rng.random() < 0.3))
            spans.append(Span(" "))
        merged = inline.merge(spans)
        assert inline.plain(inline.write(merged)) == "".join(s.text for s in merged)
