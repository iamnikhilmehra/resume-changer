"""Word downloads, and resumes that keep the design of the user's own file."""

import io

import pytest
from docx import Document
from docx.shared import Pt
from sqlalchemy import text

from app.content.models import ResumeContent
from app.documents.convert import ConvertError, LibreOffice
from app.documents.docx_export import export_docx
from app.documents.docx_reader import read_docx
from app.documents.pdf import read_pdf
from app.latex.compile import find_pdflatex
from app.tasks.worker import Worker
from tests import docx_samples
from tests.conftest import ORIGIN, error_code
from tests.samples import sample
from tests.test_documents import blank_pdf
from tests.test_imports import confirm, start
from tests.test_imports import get as get_import
from tests.test_resumes import create, save
from tests.test_tailoring import HIDE, REWRITE, ScriptedAI, add_job, apply, begin, decide, draft
from tests.test_tailoring import get as get_tailoring

needs_latex = pytest.mark.skipif(not find_pdflatex(""), reason="LaTeX is not installed")


class StubConverter:
    """Stands in for LibreOffice, which is a large separate program."""

    def __init__(self, pdf=None):
        self.pdf, self.seen = pdf or blank_pdf(), []

    def convert(self, data, source, target):
        self.seen.append((data, source, target))
        return self.pdf if target == "pdf" else docx_samples.resume_docx()


@pytest.fixture
def worker(ctx):
    return Worker(ctx)


@pytest.fixture
def own_file(client, ctx, worker):
    """A resume that keeps the design of an uploaded Word file."""
    ctx.converter = None
    import_id = start(client)
    worker.run_all()
    return confirm(client, get_import(client, import_id)).json()["resume"]


def export(client, worker, resume, format, number=1):
    response = client.post(f"/resumes/{resume['id']}/versions/{number}/exports", json={"format": format})
    assert response.status_code == 202, response.text
    worker.run_all()
    return client.get(f"/tasks/{response.json()['task']['id']}").json()["task"]


def download(client, task) -> bytes:
    assert task["status"] == "succeeded", task
    return client.get(f"{ORIGIN}{task['result']['file']['url']}").content


def save_own(client, resume, content):
    return client.put(
        f"/resumes/{resume['id']}/working",
        json={"content": content, "render_mode": "original_file", "template_id": None,
              "rev": resume["working"]["rev"]},
    )  # fmt: skip


# --- the plain Word file


def test_the_word_file_holds_everything_visible_in_order():
    found = [p.text for p in read_docx(export_docx(ResumeContent.model_validate(sample())))]
    text = "\n".join(found)
    wanted = [
        "Asha Rao", "Backend Developer", "asha@example.com", "Summary", "Backend developer with three years",
        "Experience", "Software Engineer", "Jul 2023 – Present", "Brightpath Systems", "Built the order service",
        "Worked on database performance", "Skills", "Languages: Python, SQL",
    ]  # fmt: skip
    positions = [text.index(w) for w in wanted]
    assert positions == sorted(positions)


def test_the_word_file_keeps_bold_bullets_and_links():
    read = read_docx(export_docx(ResumeContent.model_validate(sample())))
    assert "Built the order service in **FastAPI**, handling 2M requests a day" in [
        p.marked for p in read if p.is_bullet
    ]
    assert any("[GitHub](https://github.com/example)" in p.marked for p in read)


def test_the_word_file_leaves_out_hidden_and_empty_parts():
    content = sample()
    content["sections"][0]["hidden"] = True
    content["sections"][1]["entries"][0]["bullets"][2]["hidden"] = True
    content["sections"][2]["groups"] = []
    text = "\n".join(p.text for p in read_docx(export_docx(ResumeContent.model_validate(content))))
    assert "Summary" not in text and "weekly demo" not in text and "Skills" not in text


def test_an_empty_resume_still_makes_a_word_file():
    empty = ResumeContent.model_validate({"basics": {}, "sections": []})
    assert Document(io.BytesIO(export_docx(empty)))


def test_a_template_resume_can_be_downloaded_as_word(client, worker):
    template_id = client.get("/templates").json()["items"][0]["id"]
    resume = create(client, template_id, "Mine")
    save(client, resume, sample())
    client.post(f"/resumes/{resume['id']}/versions", json={"note": None})
    version = client.get(f"/resumes/{resume['id']}/versions/2").json()["version"]
    assert "docx" in version["available_formats"]
    task = export(client, worker, resume, "docx", 2)
    made = task["result"]["file"]
    assert (made["filename"], made["format"], made["page_count"]) == ("Mine v2.docx", "docx", None)
    assert "Asha Rao" in [p.text for p in read_docx(download(client, task))]


# --- the user's own Word file


def test_the_users_file_comes_back_with_only_the_text_changed(client, worker, own_file):
    content = own_file["working"]["content"]
    bullet = next(
        b for s in content["sections"] for e in s.get("entries", []) for b in e["bullets"] if "FastAPI" in b["text"]
    )
    bullet["text"] = "Designed the order service in **FastAPI**"
    assert save_own(client, own_file, content).status_code == 200
    client.post(f"/resumes/{own_file['id']}/versions", json={"note": None})
    task = export(client, worker, own_file, "docx", 2)
    document = Document(io.BytesIO(download(client, task)))
    changed = next(p for p in document.paragraphs if p.text.startswith("Designed"))
    assert {r.font.size for r in changed.runs if r.text} == {Pt(11)}
    assert document.tables and document.sections[0].header.paragraphs[0].text.startswith("asha@")
    assert task["result"]["file"]["warnings"] == []


def test_changes_that_could_not_be_placed_are_reported(client, worker, own_file):
    content = own_file["working"]["content"]
    content["basics"]["headline"] = "A new headline"
    save_own(client, own_file, content)
    client.post(f"/resumes/{own_file['id']}/versions", json={"note": None})
    [warning] = export(client, worker, own_file, "docx", 2)["result"]["file"]["warnings"]
    assert warning["code"] == "change_not_placed" and "headline" in warning["message"]


# --- every resume can be downloaded as PDF and as Word


def formats(client, resume, number=1):
    return client.get(f"/resumes/{resume['id']}/versions/{number}").json()["version"]["available_formats"]


def make_preview(client, worker, resume, rev=None):
    rev = rev or resume["working"]["rev"]
    response = client.post(f"/resumes/{resume['id']}/preview", json={"rev": rev})
    worker.run_all()
    return client.get(f"/tasks/{response.json()['task']['id']}").json()["task"]


@needs_latex
def test_every_resume_offers_pdf_and_word(client, ctx, own_file):
    template = create(client, client.get("/templates").json()["items"][0]["id"])
    assert formats(client, template) == ["pdf", "docx"]
    assert formats(client, own_file) == ["docx", "pdf"]
    ctx.converter = StubConverter()
    assert formats(client, own_file) == ["docx", "pdf"]


@needs_latex
def test_without_a_converter_the_pdf_uses_a_template_and_says_so(client, worker, own_file):
    task = export(client, worker, own_file, "pdf")
    made = task["result"]["file"]
    assert [w["code"] for w in made["warnings"]] == ["design_replaced"]
    assert made["filename"].endswith(".pdf") and made["page_count"] == 1
    words = read_pdf(download(client, task)).text
    assert "Asha Rao" in words and "Worked on database performance" in words


@needs_latex
def test_a_preview_without_a_converter_works_and_says_so(client, worker, own_file):
    task = make_preview(client, worker, own_file)
    assert task["status"] == "succeeded"
    assert [w["code"] for w in task["result"]["preview"]["warnings"]] == ["design_replaced"]


@needs_latex
def test_the_word_download_still_has_the_users_design(client, worker, own_file):
    export(client, worker, own_file, "pdf")
    task = export(client, worker, own_file, "docx")
    assert task["result"]["file"]["warnings"] == []
    assert Document(io.BytesIO(download(client, task))).tables


@needs_latex
def test_the_real_design_is_used_as_soon_as_there_is_a_converter(client, ctx, worker, own_file):
    """The replaced PDF made earlier must not be reused, in either direction."""
    replaced = download(client, export(client, worker, own_file, "pdf"))
    ctx.converter = StubConverter()
    real = export(client, worker, own_file, "pdf")
    assert download(client, real) == ctx.converter.pdf
    assert real["result"]["file"]["warnings"] == []
    ctx.converter = None
    assert download(client, export(client, worker, own_file, "pdf")) == replaced


@needs_latex
def test_pages_of_a_replaced_design_are_not_compared_or_remembered(client, ctx, worker, own_file):
    """They belong to another design, so "it is longer now" would be wrong."""
    with ctx.engine.begin() as connection:
        connection.execute(text("UPDATE resume_versions SET page_count = 1"))
    content = own_file["working"]["content"]
    summary = next(s for s in content["sections"] if s["type"] == "summary")
    content["sections"] += [
        summary | {"id": f"00000000-0000-4000-8000-00000000000{n}", "text": "A long line of text. " * 70}
        for n in range(8)
    ]
    assert save_own(client, own_file, content).status_code == 200
    client.post(f"/resumes/{own_file['id']}/versions", json={"note": None})
    made = export(client, worker, own_file, "pdf", 2)["result"]["file"]
    assert made["page_count"] > 1
    assert [w["code"] for w in made["warnings"]] == ["design_replaced"]
    version = client.get(f"/resumes/{own_file['id']}/versions/2").json()["version"]
    assert version["page_count"] is None


def test_with_neither_program_only_word_is_offered_and_the_preview_fails_clearly(client, ctx, worker, own_file):
    ctx.compiler = None
    assert formats(client, own_file) == ["docx"]
    task = make_preview(client, worker, own_file)
    assert (task["status"], task["error"]["code"]) == ("failed", "pdf_unavailable")


def test_with_a_converter_the_changed_file_becomes_a_pdf(client, ctx, worker, own_file):
    ctx.converter = StubConverter()
    content = own_file["working"]["content"]
    content["basics"]["full_name"] = "Asha R. Rao"
    rev = save_own(client, own_file, content).json()["working"]["rev"]
    response = client.post(f"/resumes/{own_file['id']}/preview", json={"rev": rev})
    worker.run_all()
    task = client.get(f"/tasks/{response.json()['task']['id']}").json()["task"]
    assert task["result"]["preview"]["page_count"] == 1
    sent, source, target = ctx.converter.seen[-1]
    assert (source, target) == ("docx", "pdf")
    assert "Asha R. Rao" in [p.text for p in read_docx(sent)]


def test_an_upload_gets_a_pdf_of_the_original_when_there_is_a_converter(client, ctx, worker):
    ctx.converter = StubConverter()
    import_id = start(client)
    worker.run_all()
    item = get_import(client, import_id)
    assert client.get(f"{ORIGIN}{item['original_preview_url']}").content == ctx.converter.pdf


def test_an_upload_still_works_when_the_converter_fails(client, ctx, worker):
    class Broken:
        def convert(self, *args):
            raise ConvertError("no")

    ctx.converter = Broken()
    import_id = start(client)
    worker.run_all()
    item = get_import(client, import_id)
    assert (item["status"], item["original_preview_url"]) == ("needs_review", None)


def test_switching_to_a_template_and_back(client, worker, own_file):
    template_id = client.get("/templates").json()["items"][0]["id"]
    switched = client.put(
        f"/resumes/{own_file['id']}/working",
        json={"content": own_file["working"]["content"], "render_mode": "template",
              "template_id": template_id, "rev": own_file["working"]["rev"]},
    ).json()["working"]  # fmt: skip
    assert (switched["render_mode"], switched["keep_look"]["available"]) == ("template", True)
    back = client.put(
        f"/resumes/{own_file['id']}/working",
        json={"content": switched["content"], "render_mode": "original_file", "template_id": None,
              "rev": switched["rev"]},
    )  # fmt: skip
    assert back.status_code == 200


def test_tailoring_the_users_own_file_end_to_end(client, ctx, worker, own_file):
    """The main journey: upload Word, tailor, accept, download the same file with new words."""
    ctx.ai = ScriptedAI([REWRITE, HIDE, draft("add_skill", "g1", after="Kubernetes")])
    tailoring_id = begin(client, own_file, add_job(client)).json()["tailoring_id"]
    worker.run_all()
    tailoring = get_tailoring(client, tailoring_id)
    assert [s["type"] for s in tailoring["suggestions"]] == ["rewrite", "hide", "add_skill"]
    for suggestion in tailoring["suggestions"]:
        decide(client, tailoring, suggestion, "accepted")
    made = apply(client, tailoring).json()["resume"]
    assert made["working"]["render_mode"] == "original_file"

    task = export(client, worker, made, "docx")
    found = [p.text for p in read_docx(download(client, task))]
    assert "Improved PostgreSQL query performance for the order service" in found
    assert "Worked on database performance" not in found
    assert "Organised the team's weekly demo" not in found
    assert "Python, SQL, Kubernetes" in found
    assert task["result"]["file"]["warnings"] == []


def test_a_copy_of_the_users_own_file_still_keeps_its_look(client, worker, own_file):
    copy = client.post(f"/resumes/{own_file['id']}/duplicate", json={"title": "Copy"}).json()["resume"]
    client.delete(f"/resumes/{own_file['id']}")
    worker.clean_up()
    assert "Asha Rao" in [p.text for p in read_docx(download(client, export(client, worker, copy, "docx")))]


def test_secrets_are_not_passed_to_libreoffice(monkeypatch):
    monkeypatch.setenv("RC_ANTHROPIC_API_KEY", "secret")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "secret")
    assert "secret" not in LibreOffice("soffice").environment().values()


def test_a_missing_program_is_a_clean_failure():
    with pytest.raises(ConvertError):
        LibreOffice("C:/does/not/exist/soffice.exe").convert(b"x", "docx", "pdf")


def test_old_doc_files_need_the_converter(client, ctx, worker):
    ctx.converter = None
    ole = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 600
    response = client.post("/imports", files={"file": ("old.doc", ole, "application/msword")})
    assert error_code(response) in ("file_unreadable", "unsupported_file")
