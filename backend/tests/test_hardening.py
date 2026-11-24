"""Things that only go wrong with many users, bad luck, or bad intentions."""

import base64
import os
import threading
import time
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import event, text

from app import security
from app.storage import LocalStorage
from app.tasks.worker import Worker
from tests.conftest import PASSWORD, error_code
from tests.samples import uid
from tests.test_exports import own_file, worker  # noqa: F401 - fixtures
from tests.test_imports import start, upload
from tests.test_resumes import create
from tests.test_tailoring import add_job

# --- size of requests


def test_a_body_that_says_it_is_too_large_is_refused_unread(client):
    response = client.post("/job-descriptions", content=b"x" * (1024 * 1024 + 1))
    assert (response.status_code, error_code(response)) == (413, "file_too_large")


def test_a_body_that_hides_its_size_is_cut_off(client):
    sent = []

    def endless():
        for _ in range(50):
            sent.append(1)
            yield b"x" * 100_000

    response = client.post("/job-descriptions", content=endless(), headers={"Content-Type": "application/json"})
    assert response.status_code in (400, 413)
    assert response.json()["error"]["code"] in ("bad_request", "file_too_large")


# --- fairness


def test_one_person_cannot_fill_the_queue(client):
    resume = create(client, client.get("/templates").json()["items"][0]["id"])
    codes = [
        client.post(f"/resumes/{resume['id']}/versions/1/exports", json={"format": "docx"}).status_code
        for _ in range(21)
    ]
    assert codes[:20] == [202] * 20
    limited = client.post(f"/resumes/{resume['id']}/versions/1/exports", json={"format": "docx"})
    assert (codes[20], error_code(limited)) == (429, "rate_limited")


def test_password_checks_do_not_all_run_at_once(monkeypatch):
    running, most, lock = 0, 0, threading.Lock()

    class Slow:
        def verify(self, *_):
            nonlocal running, most
            with lock:
                running += 1
                most = max(most, running)
            time.sleep(0.05)
            with lock:
                running -= 1

    monkeypatch.setattr(security, "_hasher", Slow())
    threads = [threading.Thread(target=security.verify_password, args=("x", "y")) for _ in range(20)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert most <= 4


# --- two things at the same moment


def test_two_sign_ups_at_the_same_moment_both_get_the_same_answer(people, ctx):
    clients = [people.new_client() for _ in range(4)]
    answers = []
    barrier = threading.Barrier(len(clients))

    def go(client):
        barrier.wait()
        body = {"name": "Asha", "email": "same@example.com", "password": PASSWORD}
        answers.append(client.post("/auth/signup", json=body).status_code)

    threads = [threading.Thread(target=go, args=(c,)) for c in clients]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert answers == [202] * 4
    with ctx.engine.begin() as connection:
        assert connection.execute(text("SELECT count(*) FROM users")).scalar_one() == 1


def test_the_last_of_the_allowance_is_not_spent_twice(client, people, ctx):
    ctx.settings.monthly_imports = 1
    answers = []
    barrier = threading.Barrier(3)
    tabs = [people.new_client(cookies={"rc_session": client.cookies["rc_session"]}) for _ in range(3)]

    def go(tab):
        barrier.wait()
        answers.append(upload(tab).status_code)

    threads = [threading.Thread(target=go, args=(tab,)) for tab in tabs]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(answers) == [202, 429, 429]


# --- nothing is left behind


def test_an_account_with_an_uploaded_word_file_can_be_deleted(client, ctx, own_file):
    assert client.request("DELETE", "/me", json={"confirm_email": "asha@example.com"}).status_code == 204
    assert [p for p in ctx.settings.storage_dir.rglob("*") if p.is_file()] == []


def test_stored_files_the_database_does_not_know_are_removed_later(client, ctx):
    start(client)
    [known] = [p for p in ctx.settings.storage_dir.rglob("*") if p.is_file()]
    ctx.storage.put("users/gone/leftover", b"private")
    ctx.storage.put("users/gone/fresh", b"just written")
    old = (datetime.now(UTC) - timedelta(days=2)).timestamp()
    for path in (known, ctx.settings.storage_dir / "users/gone/leftover"):
        os.utime(path, (old, old))
    Worker(ctx).clean_up()
    left = {p.name for p in ctx.settings.storage_dir.rglob("*") if p.is_file()}
    assert left == {known.name, "fresh"}


def test_many_files_can_be_stored_at_the_same_moment(tmp_path):
    """On Windows, looking a path up while its folders are being made gave a wrong answer now and then."""
    problems = []

    def go(storage, number, barrier):
        barrier.wait()
        try:
            storage.put(f"users/{number % 2}/{number}", b"x")
            storage.get(f"users/{number % 2}/{number}")
        except Exception as error:
            problems.append(error)

    for attempt in range(40):
        storage, barrier = LocalStorage(tmp_path / f"storage{attempt}"), threading.Barrier(8)
        threads = [threading.Thread(target=go, args=(storage, n, barrier)) for n in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    assert problems == []


def test_storage_keys_cannot_leave_the_folder(ctx):
    for key in (
        "../outside",
        "users/../../outside",
        "/etc/passwd",
        "C:/Windows/win.ini",
        "",
        "a//b",
        "a/./b",
        "a\\b",
        "a:b",
    ):
        with pytest.raises(ValueError):
            ctx.storage.get(key)


# --- lists stay small and quick


class Queries:
    def __init__(self, engine):
        self.engine, self.statements = engine, []

    def __enter__(self):
        event.listen(self.engine, "before_cursor_execute", self._note)
        return self

    def __exit__(self, *_):
        event.remove(self.engine, "before_cursor_execute", self._note)

    def _note(self, conn, cursor, statement, *_):
        self.statements.append(statement)


def test_listing_resumes_does_not_load_their_content_or_query_per_row(client, ctx):
    template_id = client.get("/templates").json()["items"][0]["id"]
    for number in range(3):
        create(client, template_id, f"R{number}")
    with Queries(ctx.engine) as few:
        client.get("/resumes")
    for number in range(6):
        create(client, template_id, f"S{number}")
    with Queries(ctx.engine) as many:
        client.get("/resumes")
    assert len(many.statements) == len(few.statements)
    assert "working_content" not in " ".join(many.statements)
    assert "source_content" not in " ".join(many.statements)


def test_versions_saved_in_the_same_moment_are_listed_newest_first(client, ctx):
    """Restoring saves two versions at once, with the same time."""
    resume = create(client, client.get("/templates").json()["items"][0]["id"])
    for _ in range(6):
        client.post(f"/resumes/{resume['id']}/versions", json={"note": None})
    with ctx.engine.begin() as connection:
        connection.execute(text("UPDATE resume_versions SET created_at = now()"))
    seen, cursor = [], None
    while cursor or not seen:
        params = {"limit": 3} | ({"cursor": cursor} if cursor else {})
        page = client.get(f"/resumes/{resume['id']}/versions", params=params).json()
        seen += [v["number"] for v in page["items"]]
        cursor = page["next_cursor"]
    assert seen == [7, 6, 5, 4, 3, 2, 1]


@pytest.mark.parametrize(
    "value", ['["x", "y"]', "[5, 5]", '["2026-11-24T00:00:00", 5]', "[99999999999999, 5]", "{}", "5"]
)
def test_made_up_cursors_are_refused_not_crashed(client, value):
    resume = create(client, client.get("/templates").json()["items"][0]["id"])
    cursor = base64.urlsafe_b64encode(value.encode()).decode()
    ident = base64.urlsafe_b64encode(value.replace("5]", f'"{uid("x")}"]').encode()).decode()
    for path in ("/resumes", f"/resumes/{resume['id']}/versions"):
        for made_up in (cursor, ident):
            assert client.get(path, params={"cursor": made_up}).status_code in (200, 422)


def test_listing_versions_does_not_load_their_content(client, ctx):
    resume = create(client, client.get("/templates").json()["items"][0]["id"])
    with Queries(ctx.engine) as queries:
        client.get(f"/resumes/{resume['id']}/versions")
    assert not [s for s in queries.statements if "resume_versions.content," in s]


def test_listing_applications_does_not_query_per_row(client, ctx):
    resume = create(client, client.get("/templates").json()["items"][0]["id"])

    def add(count):
        for _ in range(count):
            body = {"job_description_id": add_job(client)["id"], "resume_id": resume["id"], "status": "saved"}
            client.post("/applications", json=body)

    add(2)
    with Queries(ctx.engine) as few:
        client.get("/applications")
    add(5)
    with Queries(ctx.engine) as many:
        client.get("/applications")
    assert len(many.statements) == len(few.statements)
    assert "job_descriptions.text" not in " ".join(many.statements)
