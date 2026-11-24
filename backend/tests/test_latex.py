"""PDF making. The compile tests run real LaTeX and read the text back out of the PDF."""

import ctypes
import re
import uuid
from urllib.parse import unquote

import pypdfium2 as pdfium
import pypdfium2.raw as raw
import pytest

from app.content.models import ResumeContent
from app.documents.pdf import read_pdf
from app.latex import escape
from app.latex.compile import CompileError, LocalCompiler, find_pdflatex
from app.latex.render import render_resume, to_latex
from app.templates import BUILTIN
from tests.samples import sample

pytestmark = pytest.mark.skipif(not find_pdflatex(""), reason="LaTeX is not installed")


@pytest.fixture(scope="module")
def compiler():
    return LocalCompiler(find_pdflatex(""))


def make(compiler, content, template="classic"):
    return render_resume(ResumeContent.model_validate(content), BUILTIN[template], compiler)


def words(pdf: bytes) -> str:
    return re.sub(r"\s+", " ", read_pdf(pdf).text)


def with_bullet(text):
    content = sample()
    content["sections"][1]["entries"][0]["bullets"][1]["text"] = text
    return content


@pytest.mark.parametrize("template", sorted(BUILTIN))
def test_every_template_prints_the_whole_sample_on_one_page(compiler, template):
    made = make(compiler, sample(), template)
    text = words(made.pdf)
    for expected in (
        "Asha Rao",
        "Backend Developer",
        "asha@example.com",
        "Pune, India",
        "GitHub",
        "Software Engineer",
        "Brightpath Systems",
        "Jul 2023",
        "Present",
        "Built the order service in FastAPI, handling 2M requests a day",
        "Worked on database performance",
        "Languages",
        "Python, SQL",
    ):
        assert expected in text, f"{expected!r} not in {text!r}"
    assert (made.page_count, made.warnings) == (1, [])


@pytest.mark.parametrize("template", sorted(BUILTIN))
def test_every_template_survives_an_empty_resume(compiler, template):
    empty = {"schema_version": 1, "basics": {}, "sections": []}
    assert make(compiler, empty, template).page_count == 1


@pytest.mark.parametrize("template", sorted(BUILTIN))
def test_every_template_handles_every_kind_of_section(compiler, template):
    content = sample()
    entry = content["sections"][1]["entries"][0]
    for kind in (
        "education",
        "projects",
        "certifications",
        "awards",
        "publications",
        "volunteering",
        "custom",
    ):
        copy = entry | {
            "id": str(uuid.uuid4()),
            "title": f"The {kind} title",
            "organization": None,
            "location": None,
            "start_date": None,
            "is_current": False,
            "date_text": "Summer 2022",
            "url": "https://example.com/a_b%20c#d?e=1&f=2",
            "note": "A *note*",
            "bullets": [],
        }
        content["sections"].append(
            {"id": str(uuid.uuid4()), "type": kind, "title": kind.title(), "hidden": False, "entries": [copy]}
        )
    text = words(make(compiler, content, template).pdf)
    assert "The awards title" in text and "Summer 2022" in text and "A note" in text


SPECIAL = r"100% of R&D: $5, #1, a_b, x^y, ~z, {curly} \backslash <tag> |pipe| \"quote\""


def test_special_characters_print_as_typed(compiler):
    text = words(make(compiler, with_bullet(SPECIAL)).pdf)
    for piece in ("100% of R&D: $5, #1, a_b", "{curly}", "\\backslash", "<tag>", "|pipe|"):
        assert piece in text, text


@pytest.mark.parametrize(
    "attack",
    [
        r"\input{C:/Windows/win.ini}",
        r"\immediate\write18{calc}",
        r"\newread\f\openin\f=secret.txt",
        "^^5cinput{secret}",
        r"}\end{document}",
        r"\VAR{secret} \BLOCK{for x in y}",
        r"\def\x{\x\x}\x",
    ],
)
def test_latex_commands_in_a_resume_are_only_text(compiler, attack):
    text = words(make(compiler, with_bullet(attack)).pdf)
    assert re.sub(r"\s", "", attack) in re.sub(r"\s", "", text)
    assert "Languages" in text, "the rest of the resume must still be there"


def test_accents_and_common_symbols_print(compiler):
    made = make(compiler, with_bullet("José Łukasz naïve – “quoted” … 5 → 9 ≥ 3 × 2 €40 ™ µs"))
    text = words(made.pdf)
    for piece in ("José", "Łukasz", "naïve", "“quoted”", "→", "≥", "×", "€40"):
        assert piece in text, text
    assert made.warnings == []


def test_the_rupee_sign_becomes_rs(compiler):
    assert "Rs 2 crore" in words(make(compiler, with_bullet("Saved ₹2 crore")).pdf)


def test_characters_that_cannot_be_printed_give_a_warning_not_a_failure(compiler):
    made = make(compiler, with_bullet("Worked in 東京 🚀"))
    assert [w["code"] for w in made.warnings] == ["characters_replaced"]
    assert "Worked in" in words(made.pdf)


def test_hidden_parts_are_left_out(compiler):
    content = sample()
    content["sections"][0]["hidden"] = True
    content["sections"][1]["entries"][0]["bullets"][2]["hidden"] = True
    text = words(make(compiler, content).pdf)
    assert "three years" not in text and "weekly demo" not in text
    assert "database performance" in text


def test_empty_sections_do_not_print_a_heading(compiler):
    content = sample()
    content["sections"][1]["entries"] = []
    content["sections"][0]["text"] = "  "
    text = words(make(compiler, content).pdf)
    assert "Experience" not in text and "Summary" not in text


def test_a_long_resume_reports_its_pages(compiler):
    content = sample()
    entry = content["sections"][1]["entries"][0]
    content["sections"][1]["entries"] = [
        entry
        | {
            "id": str(uuid.uuid4()),
            "bullets": [
                {"id": str(uuid.uuid4()), "text": "Did something useful. " * 12, "hidden": False} for _ in range(6)
            ],
        }
        for _ in range(6)
    ]
    assert make(compiler, content).page_count >= 2


def links(pdf: bytes) -> list[str]:
    """The web addresses the PDF really links to."""
    document = pdfium.PdfDocument(pdf)
    found, position, link = [], ctypes.c_int(0), raw.FPDF_LINK()
    page = document[0]
    while raw.FPDFLink_Enumerate(page.raw, position, link):
        action = raw.FPDFLink_GetAction(link)
        size = raw.FPDFAction_GetURIPath(document.raw, action, None, 0)
        buffer = ctypes.create_string_buffer(size)
        raw.FPDFAction_GetURIPath(document.raw, action, buffer, size)
        found.append(buffer.value.decode())
    document.close()
    return found


@pytest.mark.parametrize(
    "url",
    [
        "https://x.example/p?q=1%20a&b=2#part",
        "https://x.example/under_score/~home",
        "https://x.example/(brackets)",
        "https://x.example/$^{}|",
        "https://x.example/na\u00efve",
    ],
)
def test_links_lead_where_they_should(compiler, url):
    content = with_bullet("See [here](https://plain.example)")
    content["basics"]["links"][0]["url"] = url
    found = links(make(compiler, content).pdf)
    assert "mailto:asha@example.com" in found and "https://plain.example" in found
    assert url in found or url in [unquote(f) for f in found]


def test_bold_text_is_set_in_a_bold_font(compiler):
    plain = make(compiler, with_bullet("Improved it")).pdf
    bold = make(compiler, with_bullet("**Improved** it")).pdf
    assert "Improved it" in words(bold)
    assert plain != bold and to_latex("**a**").latex == r"\textbf{a}"


def test_a_document_that_never_ends_is_stopped(compiler):
    endless = r"\documentclass{article}\begin{document}\def\x{\x}\x\end{document}"
    with pytest.raises(CompileError):
        LocalCompiler(find_pdflatex(""), timeout=6).compile(endless)


def test_secrets_are_not_passed_to_latex(monkeypatch):
    monkeypatch.setenv("RC_ANTHROPIC_API_KEY", "secret")
    environment = LocalCompiler(find_pdflatex("")).environment()
    assert not [name for name in environment if "KEY" in name or name.startswith("RC_")]


def test_escape_covers_every_character_latex_treats_specially():
    for character in "\\{}$&#%_^~":
        assert escape.escape(character).latex not in ("", character)
