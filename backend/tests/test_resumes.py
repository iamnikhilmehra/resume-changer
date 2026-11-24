import pytest

from tests.conftest import error_code
from tests.samples import sample, uid


@pytest.fixture
def template_id(client):
    return client.get("/templates", params={"scope": "builtin"}).json()["items"][0]["id"]


def create(client, template_id, title="My resume"):
    response = client.post("/resumes", json={"title": title, "template_id": template_id})
    assert response.status_code == 201, response.text
    return response.json()["resume"]


def save(client, resume, content, rev=None, template_id=None):
    return client.put(
        f"/resumes/{resume['id']}/working",
        json={
            "content": content,
            "render_mode": "template",
            "template_id": template_id or resume["working"]["template_id"],
            "rev": rev if rev is not None else resume["working"]["rev"],
        },
    )


@pytest.fixture
def resume(client, template_id):
    created = create(client, template_id)
    saved = save(client, created, sample())
    assert saved.status_code == 200, saved.text
    return client.get(f"/resumes/{created['id']}").json()["resume"]


# --- templates


def test_builtin_templates_are_visible_without_signing_in(anonymous):
    items = anonymous.get("/templates").json()["items"]
    assert items and all(t["kind"] == "builtin" for t in items)
    one = anonymous.get(f"/templates/{items[0]['id']}").json()["template"]
    assert one == items[0]


def test_template_pictures_open_without_signing_in(anonymous):
    template = anonymous.get("/templates").json()["items"][0]
    picture = anonymous.get(f"http://localhost:3000{template['thumbnail_url']}")
    pdf = anonymous.get(f"http://localhost:3000{template['preview_pdf_url']}")
    assert (picture.status_code, picture.headers["content-type"]) == (200, "image/png")
    assert pdf.content.startswith(b"%PDF")


def test_private_templates_need_sign_in(anonymous, client):
    assert anonymous.get("/templates", params={"scope": "mine"}).status_code == 401
    assert client.get("/templates", params={"scope": "mine"}).json()["items"] == []


# --- creating and editing


def test_a_new_resume_is_blank_with_version_one_saved(client, template_id):
    resume = create(client, template_id, "  First  ")
    assert (resume["title"], resume["kind"], resume["latest_version"]) == ("First", "base", 1)
    assert resume["working"]["has_unsaved_changes"] is False
    assert resume["working"]["content"]["basics"]["full_name"] is None
    assert resume["working"]["keep_look"] == {"available": False, "reason": None}


def test_creating_with_an_unknown_template_is_refused(client):
    response = client.post("/resumes", json={"title": "x", "template_id": uid("nope")})
    assert (response.status_code, list(response.json()["error"]["fields"])) == (422, ["template_id"])


def test_saving_changes_the_working_copy_but_not_the_version(client, resume):
    assert resume["working"]["content"] == sample()
    assert resume["working"]["has_unsaved_changes"] is True
    version = client.get(f"/resumes/{resume['id']}/versions/1").json()["version"]
    assert version["content"]["basics"]["full_name"] is None


def test_saving_with_an_old_rev_returns_the_newer_copy(client, resume):
    newer = sample()
    newer["basics"]["headline"] = "Changed in another tab"
    assert save(client, resume, newer).status_code == 200

    mine = sample()
    mine["basics"]["headline"] = "My change"
    conflict = save(client, resume, mine)
    assert (conflict.status_code, error_code(conflict)) == (409, "stale_rev")
    current = conflict.json()["error"]["details"]["current"]
    assert current["content"]["basics"]["headline"] == "Changed in another tab"

    kept = save(client, resume, mine, rev=current["rev"])
    assert kept.json()["working"]["content"]["basics"]["headline"] == "My change"


def test_resending_a_save_whose_answer_was_lost_is_not_a_conflict(client, resume):
    changed = sample()
    changed["basics"]["headline"] = "New"
    first = save(client, resume, changed)
    again = save(client, resume, changed)
    assert again.status_code == 200
    assert again.json() == first.json()


def test_bad_content_is_refused_and_names_the_place(client, resume):
    broken = sample()
    broken["sections"][1]["entries"][0]["start_date"] = "last year"
    response = save(client, resume, broken)
    assert error_code(response) == "validation_error"
    assert any(f.endswith("start_date") for f in response.json()["error"]["fields"])


def test_broken_unicode_is_refused_not_crashed(client, resume):
    body = client.build_request("PUT", f"/resumes/{resume['id']}/working", json={}).url
    raw = '{"content": {"schema_version": 1, "basics": {"full_name": "\\ud800"}}, "rev": 1}'
    response = client.put(str(body), content=raw, headers={"Content-Type": "application/json"})
    assert (response.status_code, error_code(response)) == (422, "validation_error")


def test_keeping_a_design_that_does_not_exist_is_refused(client, resume):
    response = client.put(
        f"/resumes/{resume['id']}/working",
        json={"content": sample(), "render_mode": "original_file", "template_id": None, "rev": 2},
    )
    assert (response.status_code, error_code(response)) == (422, "keep_look_unavailable")


# --- versions


def test_saving_a_version_clears_unsaved_changes(client, resume):
    made = client.post(f"/resumes/{resume['id']}/versions", json={"note": "Ready to send"})
    assert made.status_code == 201
    version = made.json()["version"]
    assert (version["number"], version["origin"], version["note"]) == (2, "manual", "Ready to send")
    assert version["content"] == sample()
    again = client.get(f"/resumes/{resume['id']}").json()["resume"]
    assert (again["latest_version"], again["working"]["has_unsaved_changes"]) == (2, False)


def test_versions_are_listed_newest_first_without_content(client, resume):
    client.post(f"/resumes/{resume['id']}/versions", json={"note": None})
    items = client.get(f"/resumes/{resume['id']}/versions").json()["items"]
    assert [(v["number"], v["content"]) for v in items] == [(2, None), (1, None)]


def test_restoring_keeps_unsaved_work_as_a_version_first(client, resume):
    restored = client.post(f"/resumes/{resume['id']}/versions/1/restore").json()["resume"]
    assert restored["working"]["content"]["basics"]["full_name"] is None
    assert restored["working"]["has_unsaved_changes"] is False
    versions = client.get(f"/resumes/{resume['id']}/versions").json()["items"]
    assert [(v["number"], v["origin"]) for v in versions] == [(3, "restore"), (2, "manual"), (1, "manual")]
    kept = client.get(f"/resumes/{resume['id']}/versions/2").json()["version"]
    assert kept["content"] == sample()


def test_restoring_makes_older_tabs_stale(client, resume):
    client.post(f"/resumes/{resume['id']}/versions/1/restore")
    assert error_code(save(client, resume, sample())) == "stale_rev"


def test_missing_version_is_not_found(client, resume):
    assert client.get(f"/resumes/{resume['id']}/versions/99").status_code == 404


# --- managing


def test_rename_and_archive(client, resume):
    patched = client.patch(f"/resumes/{resume['id']}", json={"title": "Renamed"}).json()["resume"]
    assert (patched["title"], patched["archived"]) == ("Renamed", False)
    client.patch(f"/resumes/{resume['id']}", json={"archived": True})
    assert client.get("/resumes", params={"archived": "false"}).json()["items"] == []
    assert len(client.get("/resumes", params={"archived": "true"}).json()["items"]) == 1


def test_patch_cannot_blank_a_title(client, resume):
    response = client.patch(f"/resumes/{resume['id']}", json={"title": None})
    assert error_code(response) == "validation_error"


def test_duplicate_copies_the_working_copy(client, resume):
    copy = client.post(f"/resumes/{resume['id']}/duplicate", json={"title": "Copy"}).json()["resume"]
    assert copy["id"] != resume["id"]
    assert copy["working"]["content"] == sample()
    assert (copy["latest_version"], copy["working"]["has_unsaved_changes"]) == (1, False)


def test_delete(client, resume):
    assert client.delete(f"/resumes/{resume['id']}").status_code == 204
    assert client.get(f"/resumes/{resume['id']}").status_code == 404


def test_listing_pages_through_everything_once(client, template_id):
    for number in range(5):
        create(client, template_id, f"Resume {number}")
    seen, cursor = [], None
    while True:
        params = {"limit": 2} | ({"cursor": cursor} if cursor else {})
        page = client.get("/resumes", params=params).json()
        seen += [r["title"] for r in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert seen == [f"Resume {n}" for n in (4, 3, 2, 1, 0)]


def test_a_made_up_cursor_is_refused(client):
    assert error_code(client.get("/resumes", params={"cursor": "abc"})) == "validation_error"


# --- other people's data


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("GET", "", None),
        ("PATCH", "", {"title": "Mine now"}),
        ("DELETE", "", None),
        ("POST", "/duplicate", {"title": "Copy"}),
        ("GET", "/versions", None),
        ("GET", "/versions/1", None),
        ("POST", "/versions", {"note": None}),
        ("POST", "/versions/1/restore", None),
        ("POST", "/preview", {"rev": 1}),
        ("POST", "/versions/1/exports", {"format": "pdf"}),
        ("GET", "/tailorings", None),
        ("POST", "/tailorings", {"job_description_id": uid("any")}),
    ],
)
def test_another_persons_resume_looks_missing(people, resume, method, path, body):
    stranger = people.sign_up("stranger@example.com", "Stranger")
    response = stranger.request(method, f"/resumes/{resume['id']}{path}", json=body)
    assert (response.status_code, error_code(response)) == (404, "not_found")


def test_another_persons_working_copy_cannot_be_saved(people, resume, client):
    stranger = people.sign_up("stranger@example.com", "Stranger")
    assert save(stranger, resume, sample()).status_code == 404
    assert client.get(f"/resumes/{resume['id']}").json()["resume"]["working"]["rev"] == 2


def test_lists_only_show_your_own(people, resume):
    stranger = people.sign_up("stranger@example.com", "Stranger")
    assert stranger.get("/resumes").json()["items"] == []


def test_resumes_need_sign_in(anonymous):
    assert anonymous.get("/resumes").status_code == 401
