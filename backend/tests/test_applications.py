import pytest

from tests.conftest import error_code
from tests.samples import uid
from tests.test_resumes import create
from tests.test_tailoring import add_job


@pytest.fixture
def resume(client):
    return create(client, client.get("/templates").json()["items"][0]["id"], "For Harbor Pay")


@pytest.fixture
def job(client):
    return add_job(client, company="Harbor Pay", role_title="Backend Engineer")


def add(client, job, resume, **changes):
    body = {
        "job_description_id": job["id"],
        "resume_id": resume["id"],
        "version_number": 1,
        "status": "applied",
        "applied_on": "2026-11-24",
        "notes": "Sent by email",
    } | changes
    return client.post("/applications", json=body)


@pytest.fixture
def application(client, job, resume):
    response = add(client, job, resume)
    assert response.status_code == 201, response.text
    return response.json()["application"]


def test_an_application_remembers_which_version_went_where(application, job, resume):
    assert application["job"] == {"id": job["id"], "company": "Harbor Pay", "role_title": "Backend Engineer"}
    assert application["resume"] == {"id": resume["id"], "title": "For Harbor Pay"}
    assert (application["version_number"], application["status"]) == (1, "applied")
    assert (application["applied_on"], application["notes"]) == ("2026-11-24", "Sent by email")


def test_only_the_job_is_required(client, job):
    response = client.post("/applications", json={"job_description_id": job["id"], "status": "saved"})
    application = response.json()["application"]
    assert (application["resume"], application["version_number"], application["applied_on"]) == (
        None,
        None,
        None,
    )


def test_the_status_can_be_changed(client, application):
    changed = client.patch(f"/applications/{application['id']}", json={"status": "interviewing"})
    assert changed.json()["application"]["status"] == "interviewing"
    assert changed.json()["application"]["notes"] == "Sent by email"


def test_notes_can_be_cleared(client, application):
    changed = client.patch(f"/applications/{application['id']}", json={"notes": None})
    assert changed.json()["application"]["notes"] is None


def test_the_status_cannot_be_cleared(client, application):
    response = client.patch(f"/applications/{application['id']}", json={"status": None})
    assert error_code(response) == "validation_error"


def test_the_list_can_be_filtered(client, job, resume, application):
    add(client, job, resume, status="saved")
    items = client.get("/applications", params={"status": "applied"}).json()["items"]
    assert [i["id"] for i in items] == [application["id"]]
    assert len(client.get("/applications").json()["items"]) == 2


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"status": "winning"}, "status"),
        ({"applied_on": "yesterday"}, "applied_on"),
        ({"job_description_id": uid("nope")}, "job_description_id"),
        ({"resume_id": uid("nope")}, "resume_id"),
        ({"version_number": 9}, "version_number"),
        ({"resume_id": None}, "version_number"),
        ({"notes": "x" * 5001}, "notes"),
    ],
)
def test_bad_values_are_refused(client, job, resume, change, field):
    response = add(client, job, resume, **change)
    assert (response.status_code, list(response.json()["error"]["fields"])) == (422, [field])


def test_deleting_the_resume_keeps_the_application(client, application, resume):
    client.delete(f"/resumes/{resume['id']}")
    [item] = client.get("/applications").json()["items"]
    assert item["resume"] is None and item["job"]["company"] == "Harbor Pay"


def test_a_job_description_in_use_cannot_be_deleted(client, application, job):
    response = client.delete(f"/job-descriptions/{job['id']}")
    assert (response.status_code, error_code(response)) == (409, "wrong_state")
    client.delete(f"/applications/{application['id']}")
    assert client.delete(f"/job-descriptions/{job['id']}").status_code == 204


def test_another_persons_things_cannot_be_used_or_seen(people, client, job, resume, application):
    stranger = people.sign_up("stranger@example.com", "Stranger")
    assert list(add(stranger, job, resume).json()["error"]["fields"]) == ["job_description_id"]
    own_job = add_job(stranger)
    assert list(add(stranger, own_job, resume).json()["error"]["fields"]) == ["resume_id"]
    path = f"/applications/{application['id']}"
    assert stranger.patch(path, json={"status": "offer"}).status_code == 404
    assert stranger.delete(path).status_code == 404
    assert stranger.get("/applications").json()["items"] == []


def test_deleting_the_account_works_with_applications(client, application):
    assert client.request("DELETE", "/me", json={"confirm_email": "asha@example.com"}).status_code == 204
