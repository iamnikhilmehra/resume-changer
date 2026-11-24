"""Changing text inside the user's own Word file without disturbing its design."""

import copy
import io
import uuid
import zipfile

import pytest
from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from docx.shared import Pt

from app import importing
from app.content.models import ResumeContent
from app.documents.docx_reader import read_docx
from app.documents.docx_writer import apply_changes
from tests import docx_samples
from tests.docx_samples import save
from tests.test_importing import word_import


@pytest.fixture
def original():
    _, content, places = word_import()
    return docx_samples.resume_docx(), content, places


def edit(content: ResumeContent, change) -> ResumeContent:
    data = copy.deepcopy(content.to_json())
    change(data)
    return ResumeContent.model_validate(data)


def job(data):
    return data["sections"][1]["entries"][0]


def bullet(data, index):
    return job(data)["bullets"][index]


def rewrite(original, change):
    data, content, places = original
    return apply_changes(data, content, places, edit(content, change))


def texts(data):
    return [p.text for p in read_docx(data)]


def paragraph(data, start):
    return next(p for p in Document(io.BytesIO(data)).paragraphs if p.text.startswith(start))


def new_bullet(text):
    return {"id": str(uuid.uuid4()), "text": text, "hidden": False}


def test_no_changes_leave_the_text_as_it_was(original):
    made, problems = rewrite(original, lambda data: None)
    assert (texts(made), problems) == (texts(original[0]), [])


def test_a_rewritten_bullet_keeps_its_fonts(original):
    def change(data):
        bullet(data, 0)["text"] = "Designed the order service in **FastAPI**, serving 2M requests a day"

    made, problems = rewrite(original, change)
    runs = [r for r in paragraph(made, "Designed").runs if r.text]
    assert "".join(r.text for r in runs) == "Designed the order service in FastAPI, serving 2M requests a day"
    assert {r.font.size for r in runs} == {Pt(11)}
    assert {str(r.font.color.rgb) for r in runs} == {"333333"}
    assert [r.text for r in runs if r.bold] == ["FastAPI"]
    assert paragraph(made, "Designed").style.name == "List Bullet"
    assert problems == []


def test_only_the_changed_bullet_changes(original):
    def change(data):
        bullet(data, 1)["text"] = "Improved database performance"

    made, _ = rewrite(original, change)
    before, after = texts(original[0]), texts(made)
    assert [(b, a) for b, a in zip(before, after, strict=True) if b != a] == [
        ("Worked on database performance", "Improved database performance")
    ]


def test_new_bold_words_become_bold(original):
    def change(data):
        bullet(data, 1)["text"] = "Worked on **PostgreSQL** performance"

    made, _ = rewrite(original, change)
    runs = paragraph(made, "Worked on PostgreSQL").runs
    assert [r.text for r in runs if r.bold] == ["PostgreSQL"]


def test_words_that_are_no_longer_bold_become_plain(original):
    def change(data):
        bullet(data, 0)["text"] = "Built the order service in FastAPI, handling 2M requests a day"

    made, _ = rewrite(original, change)
    assert not [r for r in paragraph(made, "Built").runs if r.bold and r.text]


def test_hidden_bullets_are_taken_out(original):
    def change(data):
        bullet(data, 1)["hidden"] = True

    made, problems = rewrite(original, change)
    assert "Worked on database performance" not in texts(made)
    assert len(texts(made)) == len(texts(original[0])) - 1
    assert problems == []


def test_deleted_bullets_are_taken_out(original):
    made, _ = rewrite(original, lambda data: job(data)["bullets"].pop(0))
    assert not [t for t in texts(made) if "order service" in t]


def test_bullets_can_be_reordered(original):
    def change(data):
        job(data)["bullets"].reverse()

    made, problems = rewrite(original, change)
    bullets = [p.text for p in read_docx(made) if p.is_bullet]
    assert [b.split()[0] for b in bullets] == ["Organised", "Worked", "Built"]
    assert paragraph(made, "Built").runs[0].font.size == Pt(11)
    assert problems == []


def test_a_new_bullet_looks_like_its_neighbours(original):
    def change(data):
        job(data)["bullets"].insert(1, new_bullet("Wrote **Docker** files"))

    made, problems = rewrite(original, change)
    bullets = [p.text for p in read_docx(made) if p.is_bullet]
    assert bullets[1] == "Wrote Docker files"
    assert paragraph(made, "Wrote").style.name == "List Bullet"
    assert problems == []


def test_hide_rewrite_add_and_reorder_together(original):
    def change(data):
        bullets = job(data)["bullets"]
        bullets[0]["text"] = "Built the order service"
        bullets[2]["hidden"] = True
        bullets.insert(0, new_bullet("Brand new"))
        bullets[1], bullets[2] = bullets[2], bullets[1]

    made, problems = rewrite(original, change)
    assert [p.text for p in read_docx(made) if p.is_bullet] == [
        "Brand new", "Worked on database performance", "Built the order service",
    ]  # fmt: skip
    assert problems == []


def test_skills_in_a_table_are_updated(original):
    def change(data):
        data["sections"][2]["groups"][0]["skills"].append("FastAPI")

    made, problems = rewrite(original, change)
    assert "Python, SQL, FastAPI" in texts(made)
    assert problems == []


def test_the_separator_between_skills_is_kept():
    document = Document()
    document.add_paragraph("Languages: Python | SQL | Go")
    data = save(document)
    content = ResumeContent.model_validate({
        "basics": {},
        "sections": [{
            "id": str(uuid.uuid4()), "type": "skills", "title": "Skills", "hidden": False,
            "groups": [{"id": str(uuid.uuid4()), "name": "Languages", "skills": ["Python", "SQL", "Go"],
                        "hidden": False}],
        }],
    })  # fmt: skip
    places = importing.map_to_paragraphs(content, read_docx(data))
    changed = edit(content, lambda d: d["sections"][0]["groups"][0].update(skills=["Go", "Rust"]))
    made, _ = apply_changes(data, content, places, changed)
    assert texts(made) == ["Languages: Go | Rust"]


def test_a_changed_field_inside_a_line_keeps_the_rest(original):
    def change(data):
        job(data)["organization"] = "Brightpath Labs"

    made, problems = rewrite(original, change)
    changed = paragraph(made, "Software Engineer")
    assert changed.text == "Software Engineer, Brightpath Labs\tJul 2023 – Present"
    assert changed.runs[0].bold and changed.runs[0].text == "Software Engineer"
    assert problems == []


def test_contact_details_in_the_header_can_change(original):
    def change(data):
        data["basics"]["email"] = "new@example.com"

    made, _ = rewrite(original, change)
    assert texts(made)[0] == "new@example.com | +91 98765 43210 | Pune, India"


def test_the_summary_can_be_rewritten(original):
    def change(data):
        data["sections"][0]["text"] = "Python developer.\nThree years of experience."

    made, problems = rewrite(original, change)
    assert "Python developer. Three years of experience." in texts(made)
    assert problems == []


def test_a_hidden_section_is_taken_out_with_its_heading(original):
    def change(data):
        data["sections"][0]["hidden"] = True

    made, problems = rewrite(original, change)
    assert "Summary" not in texts(made)
    assert not [t for t in texts(made) if "three years" in t]
    assert "Experience" in texts(made)
    assert problems == []


def test_a_hidden_job_is_taken_out_but_its_section_stays(original):
    def change(data):
        job(data)["hidden"] = True

    made, _ = rewrite(original, change)
    found = " ".join(texts(made))
    assert "Brightpath" not in found and "order service" not in found
    assert "Experience" in texts(made)


def test_a_hidden_skill_group_leaves_a_valid_table(original):
    def change(data):
        data["sections"][2]["groups"][0]["hidden"] = True

    made, _ = rewrite(original, change)
    assert "Python, SQL" not in texts(made) and "Languages" not in texts(made)
    for table in Document(io.BytesIO(made)).tables:
        assert all(cell.paragraphs for row in table.rows for cell in row.cells)


def test_links_next_to_changed_text_survive():
    document = Document()
    document.add_heading("Summary", 1)
    p = document.add_paragraph("Find my old work on ")
    docx_samples.add_link(document, p, "GitHub", "https://github.com/example")
    data = save(document)
    paragraphs = read_docx(data)
    content = ResumeContent.model_validate({
        "basics": {},
        "sections": [{"id": str(uuid.uuid4()), "type": "summary", "title": "Summary", "hidden": False,
                      "text": paragraphs[1].marked}],
    })  # fmt: skip
    places = importing.map_to_paragraphs(content, paragraphs)
    changed = edit(content, lambda d: d["sections"][0].update(
        text="Find my recent work on [GitHub](https://github.com/example)"))  # fmt: skip
    made, problems = apply_changes(data, content, places, changed)
    assert read_docx(made)[1].marked == "Find my recent work on [GitHub](https://github.com/example)"
    assert problems == []


def test_a_typed_bullet_character_is_kept():
    document = Document()
    document.add_paragraph("Experience")
    document.add_paragraph("Engineer, Globex 2020 – 2021")
    document.add_paragraph("•  Did one thing")
    document.add_paragraph("•  Did another thing")
    data = save(document)
    content = ResumeContent.model_validate({
        "basics": {},
        "sections": [{
            "id": str(uuid.uuid4()), "type": "experience", "title": "Experience", "hidden": False,
            "entries": [{
                "id": str(uuid.uuid4()), "hidden": False, "title": "Engineer", "organization": "Globex",
                "location": None, "start_date": "2020", "end_date": "2021", "is_current": False,
                "date_text": None, "url": None, "note": None,
                "bullets": [new_bullet("Did one thing"), new_bullet("Did another thing")],
            }],
        }],
    })  # fmt: skip
    places = importing.map_to_paragraphs(content, read_docx(data))

    def change(d):
        bullets = d["sections"][0]["entries"][0]["bullets"]
        bullets[0]["text"] = "Finished one thing"
        bullets.append(new_bullet("A third"))

    made, _ = apply_changes(data, content, places, edit(content, change))
    assert [p.text for p in Document(io.BytesIO(made)).paragraphs][2:] == [
        "•  Finished one thing", "•  Did another thing", "•  A third",
    ]  # fmt: skip


def test_words_split_over_many_runs_are_still_found():
    """Word often cuts a sentence into pieces for spelling or editing history."""
    document = Document()
    document.add_heading("Summary", 1)
    p = document.add_paragraph()
    for piece in ("Work", "ed on da", "tabase per", "formance"):
        p.add_run(piece)
    data = save(document)
    content = ResumeContent.model_validate({
        "basics": {},
        "sections": [{"id": str(uuid.uuid4()), "type": "summary", "title": "Summary", "hidden": False,
                      "text": "Worked on database performance"}],
    })  # fmt: skip
    places = importing.map_to_paragraphs(content, read_docx(data))
    changed = edit(content, lambda d: d["sections"][0].update(text="Improved database performance"))
    made, _ = apply_changes(data, content, places, changed)
    assert texts(made)[1] == "Improved database performance"


def test_pictures_in_the_line_are_kept():
    document = Document()
    document.add_heading("Summary", 1)
    p = document.add_paragraph("Old words")
    p._p.append(parse_xml(f"<w:r {nsdecls('w')}><w:drawing/></w:r>"))
    data = save(document)
    content = ResumeContent.model_validate({
        "basics": {},
        "sections": [{"id": str(uuid.uuid4()), "type": "summary", "title": "Summary", "hidden": False,
                      "text": "Old words"}],
    })  # fmt: skip
    places = importing.map_to_paragraphs(content, read_docx(data))
    made, _ = apply_changes(data, content, places, edit(content, lambda d: d["sections"][0].update(text="New text")))
    xml = zipfile.ZipFile(io.BytesIO(made)).read("word/document.xml")
    assert b"<w:drawing/>" in xml and texts(made)[1] == "New text"


# --- what cannot be placed is reported, never lost silently


@pytest.mark.parametrize(
    ("name", "change"),
    [
        ("dates", lambda d: job(d).update(start_date="2022-01")),
        ("new entry", lambda d: d["sections"][1]["entries"].append(copy.deepcopy(job(d)) | {
            "id": str(uuid.uuid4()), "title": "New job", "bullets": []})),
        ("new section", lambda d: d["sections"].append({
            "id": str(uuid.uuid4()), "type": "summary", "title": "Extra", "hidden": False, "text": "Hi"})),
        ("section order", lambda d: d["sections"].reverse()),
        ("link", lambda d: d["basics"]["links"].append({
            "id": str(uuid.uuid4()), "label": "x", "url": "https://x.example"})),
        ("removed contact", lambda d: d["basics"].update(phone=None)),
        ("new headline", lambda d: d["basics"].update(headline="Engineer")),
        ("new skill group", lambda d: d["sections"][2]["groups"].append({
            "id": str(uuid.uuid4()), "name": "More", "skills": ["Go"], "hidden": False})),
    ],
    ids=lambda v: v if isinstance(v, str) else "",
)  # fmt: skip
def test_changes_that_cannot_be_placed_are_reported(original, name, change):
    made, problems = rewrite(original, change)
    assert len(problems) == 1, problems
    assert texts(made)


def test_a_field_that_was_never_found_is_reported(original):
    data, content, places = original
    missing = {k: v for k, v in places.items() if not k.startswith(str(content.sections[1].entries[0].bullets[1].id))}
    changed = edit(content, lambda d: bullet(d, 1).update(text="Changed"))
    made, problems = apply_changes(data, content, missing, changed)
    assert len(problems) == 1
    assert "Worked on database performance" in texts(made)
