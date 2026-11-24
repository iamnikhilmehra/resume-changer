"""Background work: previews, downloads, retries, and who may see the results."""

import re
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from app.documents.pdf import read_pdf
from app.latex.compile import CompileError, find_pdflatex
from app.tasks import queue
from app.tasks.worker import Worker
from tests.conftest import ORIGIN, error_code
from tests.samples import sample
from tests.test_resumes import create, save

needs_latex = pytest.mark.skipif(not find_pdflatex(""), reason="LaTeX is not installed")


class CountingCompiler:
    """Wraps the real compiler to count how often it runs."""

    def __init__(self, inner):
        self.inner, self.runs = inner, 0

    def compile(self, latex):
        self.runs += 1
        return self.inner.compile(latex)


class BrokenCompiler:
    def compile(self, latex):
        raise CompileError("LaTeX could not make the PDF", "secret log line")


@pytest.fixture
def worker(ctx):
    return Worker(ctx)


@pytest.fixture
def resume(client):
    template_id = client.get("/templates").json()["items"][0]["id"]
    created = create(client, template_id, "Asha: Résumé / 2026")
    assert save(client, created, sample()).status_code == 200
    return client.get(f"/resumes/{created['id']}").json()["resume"]


def finish(client, worker, response):
    assert response.status_code == 202, response.text
    worker.run_all()
    return client.get(f"/tasks/{response.json()['task']['id']}").json()["task"]


def preview(client, resume, rev=None):
    return client.post(f"/resumes/{resume['id']}/preview", json={"rev": rev or resume["working"]["rev"]})


def pdf_text(client, path):
    response = client.get(f"{ORIGIN}{path}")
    assert (response.status_code, response.headers["content-type"]) == (200, "application/pdf")
    return re.sub(r"\s+", " ", read_pdf(response.content).text)


# --- previews


@needs_latex
def test_preview_makes_a_pdf_of_the_working_copy(client, worker, resume):
    response = preview(client, resume)
    assert response.json()["task"]["status"] == "queued"
    task = finish(client, worker, response)
    assert (task["status"], task["error"]) == ("succeeded", None)
    made = task["result"]["preview"]
    assert (made["rev"], made["page_count"], made["warnings"]) == (2, 1, [])
    assert "Worked on database performance" in pdf_text(client, made["pdf_url"])


@needs_latex
def test_preview_of_unchanged_content_is_ready_at_once(client, ctx, worker, resume):
    ctx.compiler = CountingCompiler(ctx.compiler)
    finish(client, worker, preview(client, resume))
    again = preview(client, resume)
    assert again.json()["task"]["status"] == "succeeded"
    assert again.json()["task"]["result"]["preview"]["page_count"] == 1
    assert ctx.compiler.runs == 1


@needs_latex
def test_preview_sets_the_thumbnail(client, worker, resume):
    assert resume["thumbnail_url"] is None
    finish(client, worker, preview(client, resume))
    url = client.get(f"/resumes/{resume['id']}").json()["resume"]["thumbnail_url"]
    picture = client.get(f"{ORIGIN}{url}")
    assert picture.headers["content-type"] == "image/png"
    assert picture.content.startswith(b"\x89PNG")


def test_preview_of_an_old_rev_is_refused(client, resume):
    assert error_code(preview(client, resume, rev=1)) == "stale_rev"


def test_a_newer_preview_replaces_one_still_waiting(client, resume):
    first = preview(client, resume).json()["task"]
    changed = sample()
    changed["basics"]["headline"] = "New"
    rev = save(client, resume, changed).json()["working"]["rev"]
    preview(client, resume, rev)
    old = client.get(f"/tasks/{first['id']}").json()["task"]
    assert (old["status"], old["error"]["code"]) == ("failed", "superseded")


# --- downloads


@needs_latex
def test_download_uses_the_saved_version_not_the_working_copy(client, worker, resume):
    client.post(f"/resumes/{resume['id']}/versions", json={"note": None})
    changed = sample()
    changed["basics"]["full_name"] = "Unsaved Name"
    current = client.get(f"/resumes/{resume['id']}").json()["resume"]
    save(client, current, changed)

    response = client.post(f"/resumes/{resume['id']}/versions/2/exports", json={"format": "pdf"})
    made = finish(client, worker, response)["result"]["file"]
    assert (made["format"], made["page_count"]) == ("pdf", 1)
    assert "Asha Rao" in pdf_text(client, made["url"])
    version = client.get(f"/resumes/{resume['id']}/versions/2").json()["version"]
    assert version["page_count"] == 1


@needs_latex
def test_download_has_a_safe_file_name(client, worker, resume):
    response = client.post(f"/resumes/{resume['id']}/versions/1/exports", json={"format": "pdf"})
    made = finish(client, worker, response)["result"]["file"]
    assert made["filename"] == "Asha Résumé 2026 v1.pdf"
    shown = client.get(f"{ORIGIN}{made['url']}").headers["content-disposition"]
    saved = client.get(f"{ORIGIN}{made['url']}", params={"download": 1}).headers["content-disposition"]
    assert shown.startswith("inline") and saved.startswith("attachment")
    assert "R%C3%A9sum%C3%A9" in saved
    left = datetime.fromisoformat(made["expires_at"]) - datetime.now(UTC)
    assert timedelta(hours=23) < left <= timedelta(hours=24)


@needs_latex
def test_more_pages_than_the_version_before_gives_a_warning(client, worker, resume):
    client.post(f"/resumes/{resume['id']}/versions", json={"note": None})
    finish(client, worker, client.post(f"/resumes/{resume['id']}/versions/2/exports", json={"format": "pdf"}))
    longer = sample()
    longer["sections"][0]["text"] = "A long line of summary text. " * 50
    for number in range(8):
        section = sample()["sections"][0] | {"id": f"00000000-0000-4000-8000-00000000000{number}"}
        longer["sections"].append(section | {"text": "A long line of summary text. " * 50})
    current = client.get(f"/resumes/{resume['id']}").json()["resume"]
    assert save(client, current, longer).status_code == 200
    client.post(f"/resumes/{resume['id']}/versions", json={"note": None})
    response = client.post(f"/resumes/{resume['id']}/versions/3/exports", json={"format": "pdf"})
    made = finish(client, worker, response)["result"]["file"]
    assert made["page_count"] > 1
    assert [w["code"] for w in made["warnings"]] == ["page_count_increased"]


def test_a_format_the_version_does_not_offer_is_refused(client, resume):
    version = client.get(f"/resumes/{resume['id']}/versions/1").json()["version"]
    assert "tex" not in version["available_formats"]
    response = client.post(f"/resumes/{resume['id']}/versions/1/exports", json={"format": "tex"})
    assert (response.status_code, list(response.json()["error"]["fields"])) == (422, ["format"])


# --- privacy


@needs_latex
def test_files_and_tasks_are_private(client, anonymous, people, worker, resume):
    task = finish(client, worker, preview(client, resume))
    url = f"{ORIGIN}{task['result']['preview']['pdf_url']}"
    stranger = people.sign_up("stranger@example.com", "Stranger")
    assert anonymous.get(url).status_code == 401
    assert stranger.get(url).status_code == 404
    assert stranger.get(f"/tasks/{task['id']}").status_code == 404


@needs_latex
def test_deleting_the_account_deletes_its_files(client, ctx, worker, resume):
    finish(client, worker, preview(client, resume))
    stored = [p for p in ctx.settings.storage_dir.rglob("*") if p.is_file()]
    assert stored
    client.request("DELETE", "/me", json={"confirm_email": "asha@example.com"})
    assert [p for p in ctx.settings.storage_dir.rglob("*") if p.is_file()] == []


@needs_latex
def test_files_nothing_points_at_are_cleaned_up_later(client, ctx, worker, resume):
    made = finish(client, worker, preview(client, resume))["result"]["preview"]
    client.delete(f"/resumes/{resume['id']}")
    with ctx.engine.begin() as connection:
        connection.execute(text("UPDATE renders SET created_at = now() - interval '8 days'"))
        connection.execute(text("UPDATE files SET created_at = now() - interval '8 days'"))
    worker.clean_up()
    assert client.get(f"{ORIGIN}{made['pdf_url']}").status_code == 404
    assert [p for p in ctx.settings.storage_dir.rglob("*") if p.is_file()] == []


@needs_latex
def test_clean_up_keeps_files_still_in_use(client, ctx, worker, resume):
    finish(client, worker, preview(client, resume))
    with ctx.engine.begin() as connection:
        connection.execute(text("UPDATE files SET created_at = now() - interval '8 days'"))
    worker.clean_up()
    url = client.get(f"/resumes/{resume['id']}").json()["resume"]["thumbnail_url"]
    assert client.get(f"{ORIGIN}{url}").status_code == 200


# --- when things go wrong


def test_work_that_keeps_failing_stops_after_three_tries(client, ctx, worker, resume):
    ctx.compiler = BrokenCompiler()
    task_id = preview(client, resume).json()["task"]["id"]
    for _ in range(5):
        with ctx.engine.begin() as connection:
            connection.execute(text("UPDATE tasks SET run_after = now()"))
        worker.run_all()
    with ctx.engine.begin() as connection:
        assert connection.execute(text("SELECT attempts FROM tasks")).scalar_one() == 3
    task = client.get(f"/tasks/{task_id}").json()["task"]
    assert (task["status"], task["error"]["code"]) == ("failed", "server_error")
    assert "secret" not in str(task)


def test_work_waits_before_it_is_tried_again(client, ctx, worker, resume):
    ctx.compiler = BrokenCompiler()
    preview(client, resume)
    worker.run_all()
    with ctx.engine.begin() as connection:
        row = connection.execute(text("SELECT status, attempts, run_after > now() AS later FROM tasks")).one()
    assert tuple(row) == ("queued", 1, True)


def test_two_workers_never_take_the_same_task(client, ctx, resume):
    preview(client, resume)
    first = queue.claim(ctx.sessions)
    assert first is not None
    assert queue.claim(ctx.sessions) is None


def test_work_left_by_a_crashed_worker_is_picked_up_again(client, ctx, resume):
    preview(client, resume)
    queue.claim(ctx.sessions)
    with ctx.engine.begin() as connection:
        connection.execute(text("UPDATE tasks SET heartbeat_at = now() - interval '5 minutes'"))
    queue.requeue_stale(ctx.sessions)
    assert queue.claim(ctx.sessions) is not None


def test_a_worker_that_lost_its_task_cannot_write_the_result(client, ctx, resume):
    preview(client, resume)
    slow = queue.claim(ctx.sessions)
    with ctx.engine.begin() as connection:
        connection.execute(text("UPDATE tasks SET heartbeat_at = now() - interval '5 minutes'"))
    queue.requeue_stale(ctx.sessions)
    queue.claim(ctx.sessions)
    with ctx.sessions() as db:
        assert queue.mark_succeeded(db, slow, {"kind": "preview"}) is False
