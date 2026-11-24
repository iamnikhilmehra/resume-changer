"""Uploading a resume, checking it, and turning it into a resume."""

import pytest

from app.ai.base import AIRefused, AIUnavailable
from app.tasks.worker import Worker
from tests import docx_samples
from tests.conftest import ORIGIN, error_code
from tests.samples import uid
from tests.test_documents import blank_pdf

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@pytest.fixture
def worker(ctx):
    return Worker(ctx)


def upload(client, data=None, name="My CV.docx", **headers):
    files = {"file": (name, docx_samples.resume_docx() if data is None else data, DOCX)}
    return client.post("/imports", files=files, headers=headers)


def start(client, **kwargs):
    response = upload(client, **kwargs)
    assert response.status_code == 202, response.text
    return response.json()["import_id"]


def get(client, import_id):
    return client.get(f"/imports/{import_id}").json()["import"]


@pytest.fixture
def ready(client, worker):
    import_id = start(client)
    worker.run_all()
    return get(client, import_id)


@pytest.fixture
def template_id(client):
    return client.get("/templates").json()["items"][0]["id"]


def confirm(client, item, **changes):
    body = {"title": "My resume", "render_mode": "original_file", "template_id": None} | changes
    return client.post(f"/imports/{item['id']}/confirm", json=body)


# --- uploading


def test_an_upload_starts_as_processing_and_then_needs_review(client, worker):
    response = upload(client)
    assert response.json()["task"]["kind"] == "import"
    item = get(client, response.json()["import_id"])
    assert (item["status"], item["content"], item["task_id"]) == (
        "processing", None, response.json()["task"]["id"],
    )  # fmt: skip
    assert item["source"]["kind"] == "docx" and item["source"]["filename"] == "My CV.docx"

    worker.run_all()
    item = get(client, item["id"])
    assert item["status"] == "needs_review"
    task = client.get(f"/tasks/{item['task_id']}").json()["task"]
    assert task["result"] == {"kind": "import", "import_id": item["id"]}


def test_the_fields_come_from_the_whole_file(ready):
    basics = ready["content"]["basics"]
    assert (basics["full_name"], basics["email"]) == ("Asha Rao", "asha@example.com")
    text = str(ready["content"])
    for expected in ("Brightpath Systems", "Worked on database performance", "Docker"):
        assert expected in text


def test_a_skills_table_becomes_skill_groups(ready):
    [skills] = [s for s in ready["content"]["sections"] if s["type"] == "skills"]
    assert [(g["name"], g["skills"]) for g in skills["groups"]] == [
        ("Languages", ["Python", "SQL"]),
        ("Tools", ["FastAPI", "Docker"]),
    ]


def test_uploading_uses_one_of_the_monthly_allowance(client, worker):
    start(client)
    assert client.get("/me").json()["usage"]["imports"]["used"] == 1


def test_the_allowance_runs_out(client, ctx):
    ctx.settings.monthly_imports = 2
    start(client)
    start(client)
    response = upload(client)
    assert (response.status_code, error_code(response)) == (429, "usage_limit_reached")
    details = response.json()["error"]["details"]
    assert (details["kind"], details["limit"]) == ("import", 2)
    assert details["resets_at"].endswith("-01T00:00:00Z")


def test_a_refused_file_costs_nothing(client):
    response = upload(client, data=docx_samples.docx_with_macros())
    assert (response.status_code, error_code(response)) == (415, "unsupported_file")
    assert client.get("/me").json()["usage"]["imports"]["used"] == 0


def test_a_file_over_the_limit_is_refused(client):
    response = upload(client, data=b"%PDF-" + b"0" * (8 * 1024 * 1024), name="cv.pdf")
    assert (response.status_code, error_code(response)) == (413, "file_too_large")


def test_an_upload_without_a_file_is_refused(client):
    response = client.post("/imports", data={"x": "y"})
    assert (response.status_code, error_code(response)) == (422, "validation_error")


def test_retrying_with_the_same_key_does_not_start_again(client):
    key = {"Idempotency-Key": uid("click-1")}
    first, again = upload(client, **key), upload(client, **key)
    assert first.json()["import_id"] == again.json()["import_id"]
    assert client.get("/me").json()["usage"]["imports"]["used"] == 1


def test_the_same_key_for_a_different_file_is_refused(client):
    key = {"Idempotency-Key": uid("click-1")}
    upload(client, **key)
    response = upload(client, data=blank_pdf(), name="cv.pdf", **key)
    assert error_code(response) == "validation_error"


def test_two_people_can_use_the_same_key(client, people):
    key = {"Idempotency-Key": uid("click-1")}
    other = people.sign_up("other@example.com", "Other")
    assert upload(client, **key).json()["import_id"] != upload(other, **key).json()["import_id"]


# --- when reading fails


class FailingAI:
    def __init__(self, error):
        self.error = error

    def __getattr__(self, name):
        def fail(*args):
            raise self.error

        return fail


def test_a_busy_ai_is_tried_again_before_giving_up(client, ctx, worker):
    ctx.ai = FailingAI(AIUnavailable("busy"))
    import_id = start(client)
    worker.run_all()
    assert get(client, import_id)["status"] == "processing"


def test_when_the_ai_declines_the_import_fails_and_the_allowance_comes_back(client, ctx, worker):
    ctx.ai = FailingAI(AIRefused("no"))
    import_id = start(client)
    worker.run_all()
    item = get(client, import_id)
    assert (item["status"], item["error"]["code"]) == ("failed", "ai_unavailable")
    assert client.get("/me").json()["usage"]["imports"]["used"] == 0


def test_a_failed_import_can_be_deleted(client, ctx, worker):
    ctx.ai = FailingAI(AIRefused("no"))
    import_id = start(client)
    worker.run_all()
    assert client.delete(f"/imports/{import_id}").status_code == 204
    assert client.get(f"/imports/{import_id}").status_code == 404


# --- checking


def test_edits_are_saved_and_guarded_by_rev(client, ready):
    content = ready["content"]
    content["basics"]["headline"] = "Fixed by me"
    saved = client.put(f"/imports/{ready['id']}/content", json={"content": content, "rev": ready["rev"]})
    assert saved.json() == {"rev": ready["rev"] + 1}
    assert get(client, ready["id"])["content"]["basics"]["headline"] == "Fixed by me"

    content["basics"]["headline"] = "Another tab"
    stale = client.put(f"/imports/{ready['id']}/content", json={"content": content, "rev": ready["rev"]})
    assert error_code(stale) == "stale_rev"
    assert stale.json()["error"]["details"]["current"]["content"]["basics"]["headline"] == "Fixed by me"


def test_content_cannot_be_edited_before_it_is_ready(client):
    import_id = start(client)
    response = client.put(f"/imports/{import_id}/content", json={"content": {"basics": {}, "sections": []}, "rev": 1})
    assert error_code(response) == "wrong_state"


def test_the_list_can_show_only_those_waiting(client, worker, ready):
    start(client)
    items = client.get("/imports", params={"status": "needs_review"}).json()["items"]
    assert [(i["id"], i["content"]) for i in items] == [(ready["id"], None)]


# --- confirming


def test_confirming_creates_a_resume_from_the_checked_fields(client, ready, template_id):
    content = ready["content"]
    content["basics"]["headline"] = "Fixed by me"
    client.put(f"/imports/{ready['id']}/content", json={"content": content, "rev": ready["rev"]})
    response = confirm(client, ready, render_mode="template", template_id=template_id)
    assert response.status_code == 201
    resume = response.json()["resume"]
    assert resume["working"]["content"]["basics"]["headline"] == "Fixed by me"
    assert (resume["title"], resume["kind"], resume["latest_version"]) == ("My resume", "base", 1)
    version = client.get(f"/resumes/{resume['id']}/versions/1").json()["version"]
    assert version["origin"] == "import"
    item = get(client, ready["id"])
    assert (item["status"], item["resume_id"]) == ("confirmed", resume["id"])


def test_a_word_file_can_keep_its_look(client, ready):
    assert ready["keep_look"] == {"available": True, "reason": None}
    resume = confirm(client, ready).json()["resume"]
    assert resume["working"]["render_mode"] == "original_file"
    assert resume["working"]["keep_look"]["available"] is True


def test_confirming_twice_is_refused(client, ready):
    assert confirm(client, ready).status_code == 201
    again = confirm(client, ready)
    assert (again.status_code, error_code(again)) == (409, "wrong_state")


def test_confirming_before_it_is_ready_is_refused(client):
    import_id = start(client)
    assert error_code(confirm(client, {"id": import_id})) == "wrong_state"


def test_a_pdf_cannot_keep_its_look(client, worker, template_id):
    from tests.test_resumes import create

    resume = create(client, template_id)
    made = client.get(f"{ORIGIN}/api/v1/templates/{template_id}/preview.pdf").content
    import_id = start(client, data=made, name="cv.pdf")
    worker.run_all()
    item = get(client, import_id)
    assert item["keep_look"]["available"] is False
    assert "PDF" in item["keep_look"]["reason"]
    assert "Brightpath" in str(item["content"])
    assert error_code(confirm(client, item)) == "keep_look_unavailable"
    original = client.get(f"{ORIGIN}{item['original_preview_url']}")
    assert original.content == made
    assert resume["working"]["keep_look"]["available"] is False


def test_the_template_must_exist(client, ready):
    response = confirm(client, ready, render_mode="template", template_id=uid("nope"))
    assert list(response.json()["error"]["fields"]) == ["template_id"]


# --- from a summary

SUMMARY = (
    "I am Asha Rao, a backend developer at Brightpath Systems in Pune since July 2023. "
    "I built the order service in FastAPI. I know Python and SQL."
)


def test_a_resume_can_start_from_a_summary(client, worker, template_id):
    response = client.post("/imports/from-summary", json={"summary_text": SUMMARY, "template_id": template_id})
    assert response.status_code == 202
    worker.run_all()
    item = get(client, response.json()["import_id"])
    assert (item["status"], item["source"]["kind"]) == ("needs_review", "summary")
    assert (item["original_preview_url"], item["keep_look"]["available"]) == (None, False)
    assert any(f["reason"] == "missing" for f in item["flags"])
    resume = confirm(client, item, render_mode="template", template_id=template_id)
    assert resume.status_code == 201


@pytest.mark.parametrize("text", ["too short", "x" * 10_001, "\x00" * 200])
def test_summaries_have_limits(client, template_id, text):
    response = client.post("/imports/from-summary", json={"summary_text": text, "template_id": template_id})
    assert error_code(response) == "validation_error"


# --- other people


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("GET", "", None),
        ("DELETE", "", None),
        ("PUT", "/content", {"content": {"basics": {}, "sections": []}, "rev": 1}),
        ("POST", "/confirm", {"title": "x", "render_mode": "original_file", "template_id": None}),
    ],
)
def test_another_persons_import_looks_missing(people, ready, method, path, body):
    stranger = people.sign_up("stranger@example.com", "Stranger")
    response = stranger.request(method, f"/imports/{ready['id']}{path}", json=body)
    assert (response.status_code, error_code(response)) == (404, "not_found")
    assert stranger.get("/imports").json()["items"] == []
