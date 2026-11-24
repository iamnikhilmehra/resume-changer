"""Job descriptions, suggestions, and applying them."""

import pytest

from app.ai.base import AIRefused, Answer
from app.ai.schemas import (
    AddedFact,
    CoverageDraft,
    CoverageReport,
    JobFacts,
    JobRequirement,
    SuggestionDraft,
    SuggestionList,
)
from app.tasks.worker import Worker
from tests.conftest import error_code
from tests.samples import sample, uid
from tests.test_resumes import create, save

JOB_TEXT = (
    "Backend Engineer at Harbor Pay. We build payment systems used by thousands of shops every day. "
    "You will design Python APIs, tune PostgreSQL queries, and work closely with the product team. "
    "Nice to have: Kubernetes."
)


def draft(kind="rewrite", target="b2", **changes) -> SuggestionDraft:
    values = {"after": "", "order": [], "reason": "Fits the job.", "requirements": [2], "added_facts": []}
    return SuggestionDraft(type=kind, target=target, **(values | changes))


def covered(number, status="covered", evidence=("b1",), note="", question="") -> CoverageDraft:
    return CoverageDraft(requirement=number, status=status, evidence=list(evidence), note=note, question=question)


class ScriptedAI:
    """Gives fixed answers, and keeps what it was shown."""

    def __init__(self, suggestions=(), coverage=None):
        self.suggestions = list(suggestions)
        self.coverage = coverage or [
            covered(1),
            covered(2, "partial", ["b2"], "Does not say which database."),
            covered(3, "missing", [], question="Have you used Kubernetes?"),
        ]
        self.outline = ""
        self.jobs_read = 0

    def read_job(self, text):
        self.jobs_read += 1
        needs = [
            ("Design Python APIs", "must", ["Python"]),
            ("Tune PostgreSQL queries", "must", ["PostgreSQL"]),
            ("Kubernetes", "nice", ["Kubernetes"]),
        ]
        requirements = [JobRequirement(text=t, kind=k, category="skill", keywords=w) for t, k, w in needs]
        facts = JobFacts(company="Harbor Pay", role_title="Backend Engineer", requirements=requirements)
        return Answer(facts, "scripted", 100, 50)

    def check_coverage(self, outline, requirements):
        self.outline = outline
        return Answer(CoverageReport(items=self.coverage), "scripted", 100, 50)

    def suggest(self, outline, requirements, coverage):
        return Answer(SuggestionList(suggestions=self.suggestions), "scripted", 100, 50)


@pytest.fixture
def worker(ctx):
    return Worker(ctx)


@pytest.fixture
def resume(client):
    template_id = client.get("/templates").json()["items"][0]["id"]
    created = create(client, template_id, "Base resume")
    assert save(client, created, sample()).status_code == 200
    return client.get(f"/resumes/{created['id']}").json()["resume"]


def add_job(client, **changes):
    response = client.post("/job-descriptions", json={"text": JOB_TEXT} | changes)
    assert response.status_code == 201, response.text
    return response.json()["job_description"]


def begin(client, resume, job, **headers):
    return client.post(f"/resumes/{resume['id']}/tailorings", json={"job_description_id": job["id"]}, headers=headers)


def get(client, tailoring_id):
    return client.get(f"/tailorings/{tailoring_id}").json()["tailoring"]


@pytest.fixture
def tailor(client, ctx, worker, resume):
    def run(*suggestions, coverage=None):
        ctx.ai = ScriptedAI(suggestions, coverage)
        response = begin(client, resume, add_job(client))
        assert response.status_code == 202, response.text
        worker.run_all()
        return get(client, response.json()["tailoring_id"])

    return run


def decide(client, tailoring, suggestion, decision, text=None):
    body = {"decision": decision} | ({"edited_text": text} if text is not None else {})
    return client.patch(f"/tailorings/{tailoring['id']}/suggestions/{suggestion['id']}", json=body)


def apply(client, tailoring, title="For Harbor Pay"):
    return client.post(f"/tailorings/{tailoring['id']}/apply", json={"title": title})


REWRITE = draft(after="Improved PostgreSQL query performance for the order service")
REORDER = draft("reorder", "e1", order=["b2", "b1", "b3"])
HIDE = draft("hide", "b3", requirements=[])
ADD_SKILL = draft("add_skill", "g1", after="FastAPI", requirements=[1])


# --- job descriptions


def test_only_the_text_is_needed(client):
    job = add_job(client)
    assert (job["company"], job["role_title"], job["requirements"]) == (None, None, None)
    assert job["text"] == JOB_TEXT


@pytest.mark.parametrize("text", ["short", "x" * 20_001, "\x00" * 300])
def test_the_text_has_limits(client, text):
    response = client.post("/job-descriptions", json={"text": text})
    assert list(response.json()["error"]["fields"]) == ["text"]


def test_a_source_link_must_be_a_web_link(client):
    response = client.post("/job-descriptions", json={"text": JOB_TEXT, "source_url": "javascript:alert(1)"})
    assert list(response.json()["error"]["fields"]) == ["source_url"]


def test_details_can_be_corrected_but_not_the_text(client):
    job = add_job(client)
    changed = client.patch(f"/job-descriptions/{job['id']}", json={"company": "Harbor"})
    assert changed.json()["job_description"]["company"] == "Harbor"
    refused = client.patch(f"/job-descriptions/{job['id']}", json={"text": "x" * 300})
    assert error_code(refused) == "validation_error"


def test_job_descriptions_can_be_listed_and_deleted(client):
    job = add_job(client)
    assert [j["id"] for j in client.get("/job-descriptions").json()["items"]] == [job["id"]]
    assert client.delete(f"/job-descriptions/{job['id']}").status_code == 204
    assert client.get(f"/job-descriptions/{job['id']}").status_code == 404


def test_another_persons_job_description_looks_missing(people, client):
    job = add_job(client)
    stranger = people.sign_up("stranger@example.com", "Stranger")
    for method, body in (("GET", None), ("PATCH", {"company": "x"}), ("DELETE", None)):
        response = stranger.request(method, f"/job-descriptions/{job['id']}", json=body)
        assert response.status_code == 404


# --- running a tailoring


def test_starting_saves_unsaved_changes_as_a_version(client, ctx, resume):
    ctx.ai = ScriptedAI()
    response = begin(client, resume, add_job(client))
    tailoring = get(client, response.json()["tailoring_id"])
    assert (tailoring["status"], tailoring["base_version"], tailoring["coverage"]) == ("processing", 2, None)
    assert tailoring["task_id"] == response.json()["task"]["id"]
    version = client.get(f"/resumes/{resume['id']}/versions/2").json()["version"]
    assert version["content"] == sample()


def test_coverage_counts_only_what_is_covered(tailor):
    coverage = tailor()["coverage"]
    assert (coverage["covered"], coverage["total"]) == (1, 3)
    assert [i["status"] for i in coverage["items"]] == ["covered", "partial", "missing"]
    assert coverage["items"][0]["evidence"] == [
        {
            "section_id": uid("s2"),
            "entry_id": uid("e1"),
            "bullet_id": uid("b1"),
            "group_id": None,
            "field": "text",
        }
    ]
    assert coverage["items"][1]["note"] == "Does not say which database."


def test_coverage_without_evidence_is_not_believed(tailor):
    coverage = tailor(coverage=[covered(1, "covered", ["b99"]), covered(2, "covered", [])])["coverage"]
    assert [i["status"] for i in coverage["items"]] == ["missing", "missing", "missing"]


def test_missing_requirements_become_questions(client, tailor):
    tailoring = tailor()
    job = client.get(f"/job-descriptions/{tailoring['job_description_id']}").json()["job_description"]
    assert tailoring["gaps"] == [
        {"requirement_id": job["requirements"][2]["id"], "question": "Have you used Kubernetes?"}
    ]


def test_the_job_is_filled_in_and_read_only_once(client, ctx, worker, resume, tailor):
    tailoring = tailor()
    job = client.get(f"/job-descriptions/{tailoring['job_description_id']}").json()["job_description"]
    assert (job["company"], job["role_title"]) == ("Harbor Pay", "Backend Engineer")
    assert [(r["text"], r["kind"], r["category"]) for r in job["requirements"]] == [
        ("Design Python APIs", "must", "skill"),
        ("Tune PostgreSQL queries", "must", "skill"),
        ("Kubernetes", "nice", "skill"),
    ]
    begin(client, resume, job)
    worker.run_all()
    assert ctx.ai.jobs_read == 1


def test_a_company_the_user_typed_is_kept(client, ctx, worker, resume):
    ctx.ai = ScriptedAI()
    job = add_job(client, company="My spelling")
    begin(client, resume, job)
    worker.run_all()
    again = client.get(f"/job-descriptions/{job['id']}").json()["job_description"]
    assert (again["company"], again["role_title"]) == ("My spelling", "Backend Engineer")


def test_hidden_parts_are_not_shown_to_the_ai(client, ctx, worker, resume):
    content = sample()
    content["sections"][1]["entries"][0]["bullets"][0]["hidden"] = True
    content["sections"][0]["hidden"] = True
    save(client, resume, content)
    ctx.ai = ScriptedAI()
    begin(client, resume, add_job(client))
    worker.run_all()
    assert "Worked on database performance" in ctx.ai.outline
    assert "order service" not in ctx.ai.outline and "three years" not in ctx.ai.outline


def test_contact_details_are_not_shown_to_the_ai(ctx, tailor):
    tailor()
    assert "asha@example.com" not in ctx.ai.outline and "Asha" not in ctx.ai.outline


def test_starting_twice_with_the_same_key_runs_once(client, ctx, resume):
    ctx.ai = ScriptedAI()
    job, key = add_job(client), {"Idempotency-Key": uid("click")}
    first, again = begin(client, resume, job, **key), begin(client, resume, job, **key)
    assert first.json()["tailoring_id"] == again.json()["tailoring_id"]
    assert client.get("/me").json()["usage"]["tailorings"]["used"] == 1


def test_the_monthly_allowance_is_enforced(client, ctx, resume):
    ctx.settings.monthly_tailorings = 1
    job = add_job(client)
    assert begin(client, resume, job).status_code == 202
    response = begin(client, resume, job)
    assert (response.status_code, error_code(response)) == (429, "usage_limit_reached")


def test_a_failed_tailoring_gives_the_allowance_back(client, ctx, worker, resume):
    class Declines(ScriptedAI):
        def suggest(self, *args):
            raise AIRefused("no")

    ctx.ai = Declines()
    tailoring_id = begin(client, resume, add_job(client)).json()["tailoring_id"]
    worker.run_all()
    tailoring = get(client, tailoring_id)
    assert (tailoring["status"], tailoring["error"]["code"]) == ("failed", "ai_unavailable")
    assert client.get("/me").json()["usage"]["tailorings"]["used"] == 0
    assert error_code(apply(client, tailoring)) == "wrong_state"


def test_a_text_without_requirements_fails_clearly(client, ctx, worker, resume):
    class NothingFound(ScriptedAI):
        def read_job(self, text):
            return Answer(JobFacts(company="", role_title="", requirements=[]), "scripted")

    ctx.ai = NothingFound()
    tailoring_id = begin(client, resume, add_job(client)).json()["tailoring_id"]
    worker.run_all()
    assert get(client, tailoring_id)["error"]["code"] == "no_requirements"


def test_the_job_must_be_your_own(people, client, resume):
    stranger = people.sign_up("stranger@example.com", "Stranger")
    response = begin(client, resume, add_job(stranger))
    assert list(response.json()["error"]["fields"]) == ["job_description_id"]


# --- suggestions


def test_suggestions_have_the_shape_in_the_guide(tailor):
    tailoring = tailor(REWRITE, REORDER, HIDE, ADD_SKILL)
    rewrite, reorder, hide, add_skill = tailoring["suggestions"]
    assert (rewrite["type"], rewrite["before"], rewrite["decision"], rewrite["edited_text"]) == (
        "rewrite", "Worked on database performance", "pending", None,
    )  # fmt: skip
    assert rewrite["target"]["bullet_id"] == uid("b2")
    assert reorder["before"] == [uid("b1"), uid("b2"), uid("b3")]
    assert reorder["after"] == [uid("b2"), uid("b1"), uid("b3")]
    assert "before" not in hide and "after" not in hide
    assert (add_skill["after"], add_skill["target"]["group_id"]) == ("FastAPI", uid("k1"))
    requirement = tailoring["coverage"]["items"][1]["requirement_id"]
    assert rewrite["requirement_ids"] == [requirement]


def test_a_skill_that_was_not_in_the_resume_is_flagged(tailor):
    [flag] = tailor(REWRITE)["suggestions"][0]["flags"]
    assert (flag["code"], flag["text"]) == ("new_skill", "PostgreSQL")
    assert "PostgreSQL" in flag["message"]


def test_numbers_and_bigger_claims_are_flagged(tailor):
    flags = tailor(draft(after="Led database work and cut costs by 40%"))["suggestions"][0]["flags"]
    assert {(f["code"], f["text"]) for f in flags} == {("new_number", "40%"), ("new_claim", "Led")}


def test_what_the_ai_admits_to_adding_is_flagged_too(tailor):
    added = [AddedFact(text="quarterly audits", kind="claim")]
    flags = tailor(draft(after="Worked on database performance and quarterly audits", added_facts=added))
    assert [(f["code"], f["text"]) for f in flags["suggestions"][0]["flags"]] == [("new_claim", "quarterly audits")]


def test_an_admitted_fact_that_is_already_in_the_resume_is_not_flagged(tailor):
    added = [AddedFact(text="FastAPI", kind="skill")]
    tailoring = tailor(draft(after="Worked on FastAPI database performance", added_facts=added))
    assert tailoring["suggestions"][0]["flags"] == []


def test_flag_text_can_be_found_in_the_new_text(tailor):
    suggestion = tailor(draft(after="Led 12 people at Globex using **Google Cloud**"))["suggestions"][0]
    assert suggestion["flags"]
    assert all(f["text"] in suggestion["after"] for f in suggestion["flags"])


def test_a_skill_backed_by_the_resume_is_not_flagged_but_another_is(tailor):
    backed, unbacked = tailor(ADD_SKILL, draft("add_skill", "g1", after="Kubernetes"))["suggestions"]
    assert backed["flags"] == []
    assert [f["code"] for f in unbacked["flags"]] == ["new_skill"]


@pytest.mark.parametrize(
    "bad",
    [
        draft(target="b99", after="Something else"),
        draft(target="e1", after="Not a text"),
        draft(after="Worked on database performance"),
        draft(after="   "),
        draft(after="x" * 601),
        draft("hide", "h1"),
        draft("reorder", "e1", order=["b1", "b2"]),
        draft("reorder", "e1", order=["b1", "b2", "b3"]),
        draft("reorder", "e1", order=["b1", "b2", "b9"]),
        draft("reorder", "b1", order=["b1"]),
        draft("add_skill", "g1", after="python"),
        draft("add_skill", "b1", after="FastAPI"),
    ],
    ids=[
        "unknown place", "not text", "no change", "empty", "too long", "hide headline", "missing one",
        "same order", "stranger", "nothing to order", "already listed", "not a group",
    ],
)  # fmt: skip
def test_unusable_suggestions_are_dropped(tailor, bad):
    assert [s["type"] for s in tailor(bad, HIDE)["suggestions"]] == ["hide"]


def test_only_the_first_suggestion_for_a_place_is_kept(tailor):
    tailoring = tailor(REWRITE, draft(after="A second opinion"), HIDE, HIDE)
    assert [s["type"] for s in tailoring["suggestions"]] == ["rewrite", "hide"]


def test_a_place_is_not_both_rewritten_and_hidden(tailor):
    tailoring = tailor(REWRITE, draft("hide", "b2"))
    assert [s["type"] for s in tailoring["suggestions"]] == ["rewrite"]


# --- deciding


def test_decisions_are_saved(client, tailor):
    tailoring = tailor(REWRITE, HIDE)
    rewrite, hide = tailoring["suggestions"]
    assert decide(client, tailoring, rewrite, "accepted").json()["suggestion"]["decision"] == "accepted"
    decide(client, tailoring, hide, "rejected")
    assert [s["decision"] for s in get(client, tailoring["id"])["suggestions"]] == ["accepted", "rejected"]


def test_a_decision_can_be_changed_and_drops_old_text(client, tailor):
    tailoring = tailor(REWRITE)
    [rewrite] = tailoring["suggestions"]
    edited = decide(client, tailoring, rewrite, "edited", "Tuned MySQL queries").json()["suggestion"]
    assert (edited["decision"], edited["edited_text"]) == ("edited", "Tuned MySQL queries")
    back = decide(client, tailoring, rewrite, "rejected").json()["suggestion"]
    assert (back["decision"], back["edited_text"]) == ("rejected", None)


@pytest.mark.parametrize(
    ("decision", "text"),
    [("edited", None), ("edited", "  "), ("edited", "x" * 601), ("accepted", "extra"), ("maybe", None)],
)
def test_bad_decisions_are_refused(client, tailor, decision, text):
    tailoring = tailor(REWRITE)
    response = decide(client, tailoring, tailoring["suggestions"][0], decision, text)
    assert (response.status_code, error_code(response)) == (422, "validation_error")


def test_only_text_suggestions_can_be_edited(client, tailor):
    tailoring = tailor(HIDE)
    response = decide(client, tailoring, tailoring["suggestions"][0], "edited", "text")
    assert error_code(response) == "validation_error"


def test_accept_all_skips_flagged_suggestions_and_earlier_decisions(client, tailor):
    tailoring = tailor(REWRITE, REORDER, HIDE)
    decide(client, tailoring, tailoring["suggestions"][2], "rejected")
    after = client.post(f"/tailorings/{tailoring['id']}/accept-unflagged").json()["tailoring"]
    assert [s["decision"] for s in after["suggestions"]] == ["pending", "accepted", "rejected"]


# --- applying


def test_applying_makes_a_tailored_copy_and_leaves_the_base_alone(client, tailor, resume):
    tailoring = tailor(REWRITE, REORDER, HIDE, ADD_SKILL)
    for suggestion in tailoring["suggestions"]:
        decide(client, tailoring, suggestion, "accepted")
    response = apply(client, tailoring)
    assert response.status_code == 201
    made = response.json()["resume"]
    assert (made["title"], made["kind"], made["base_resume_id"]) == (
        "For Harbor Pay",
        "tailored",
        resume["id"],
    )
    assert (made["job"]["company"], made["latest_version"]) == ("Harbor Pay", 1)
    content = made["working"]["content"]
    bullets = content["sections"][1]["entries"][0]["bullets"]
    assert [(b["text"], b["hidden"]) for b in bullets] == [
        ("Improved PostgreSQL query performance for the order service", False),
        ("Built the order service in **FastAPI**, handling 2M requests a day", False),
        ("Organised the team's weekly demo", True),
    ]
    assert content["sections"][2]["groups"][0]["skills"] == ["Python", "SQL", "FastAPI"]
    version = client.get(f"/resumes/{made['id']}/versions/1").json()["version"]
    assert version["origin"] == "tailoring"

    base = client.get(f"/resumes/{resume['id']}").json()["resume"]
    assert base["working"]["content"] == sample()
    finished = get(client, tailoring["id"])
    assert (finished["status"], finished["result_resume_id"]) == ("applied", made["id"])


def test_pending_and_rejected_suggestions_change_nothing(client, tailor):
    tailoring = tailor(REWRITE, HIDE)
    decide(client, tailoring, tailoring["suggestions"][1], "rejected")
    assert apply(client, tailoring).json()["resume"]["working"]["content"] == sample()


def test_an_edited_suggestion_uses_the_users_words(client, tailor):
    tailoring = tailor(REWRITE)
    decide(client, tailoring, tailoring["suggestions"][0], "edited", "Tuned MySQL queries")
    content = apply(client, tailoring).json()["resume"]["working"]["content"]
    assert content["sections"][1]["entries"][0]["bullets"][1]["text"] == "Tuned MySQL queries"


def test_the_summary_and_headline_can_be_rewritten(client, tailor):
    tailoring = tailor(draft(target="t1", after="Python developer."), draft(target="h1", after="Python Developer"))
    for suggestion in tailoring["suggestions"]:
        decide(client, tailoring, suggestion, "accepted")
    content = apply(client, tailoring).json()["resume"]["working"]["content"]
    assert content["sections"][0]["text"] == "Python developer."
    assert content["basics"]["headline"] == "Python Developer"


def test_later_edits_to_the_base_do_not_leak_into_the_copy(client, tailor, resume):
    tailoring = tailor(REWRITE)
    changed = sample()
    changed["basics"]["full_name"] = "Changed Later"
    save(client, resume, changed)
    content = apply(client, tailoring).json()["resume"]["working"]["content"]
    assert content["basics"]["full_name"] == "Asha Rao"


def test_reordering_keeps_hidden_items_where_they_were(client, ctx, worker, resume):
    content = sample()
    content["sections"][1]["entries"][0]["bullets"][1]["hidden"] = True
    save(client, resume, content)
    ctx.ai = ScriptedAI([draft("reorder", "e1", order=["b2", "b1"])])
    tailoring_id = begin(client, resume, add_job(client)).json()["tailoring_id"]
    worker.run_all()
    tailoring = get(client, tailoring_id)
    decide(client, tailoring, tailoring["suggestions"][0], "accepted")
    made = apply(client, tailoring).json()["resume"]["working"]["content"]
    ids = [b["id"] for b in made["sections"][1]["entries"][0]["bullets"]]
    assert ids == [uid("b3"), uid("b2"), uid("b1")]


def test_applying_twice_is_refused(client, tailor):
    tailoring = tailor(REWRITE)
    assert apply(client, tailoring).status_code == 201
    again = apply(client, tailoring)
    assert (again.status_code, error_code(again)) == (409, "wrong_state")


def test_nothing_can_change_after_applying_or_discarding(client, tailor):
    tailoring = tailor(REWRITE)
    assert client.post(f"/tailorings/{tailoring['id']}/discard").status_code == 204
    assert get(client, tailoring["id"])["status"] == "discarded"
    assert error_code(apply(client, tailoring)) == "wrong_state"
    assert error_code(decide(client, tailoring, tailoring["suggestions"][0], "accepted")) == "wrong_state"
    assert error_code(client.post(f"/tailorings/{tailoring['id']}/accept-unflagged")) == "wrong_state"


def test_applying_before_it_is_ready_is_refused(client, ctx, resume):
    ctx.ai = ScriptedAI()
    tailoring_id = begin(client, resume, add_job(client)).json()["tailoring_id"]
    assert error_code(apply(client, {"id": tailoring_id})) == "wrong_state"


def test_the_list_leaves_out_suggestions(client, tailor, resume):
    tailoring = tailor(REWRITE)
    [item] = client.get(f"/resumes/{resume['id']}/tailorings").json()["items"]
    assert (item["id"], item["suggestions"]) == (tailoring["id"], [])


def test_another_persons_tailoring_looks_missing(people, client, tailor):
    tailoring = tailor(REWRITE)
    stranger = people.sign_up("stranger@example.com", "Stranger")
    path = f"/tailorings/{tailoring['id']}"
    for method, tail, body in (
        ("GET", "", None),
        ("POST", "/apply", {"title": "x"}),
        ("POST", "/discard", None),
        ("POST", "/accept-unflagged", None),
        ("PATCH", f"/suggestions/{tailoring['suggestions'][0]['id']}", {"decision": "accepted"}),
    ):
        assert stranger.request(method, path + tail, json=body).status_code == 404


def test_a_suggestion_must_belong_to_the_tailoring(client, tailor):
    first, second = tailor(REWRITE), tailor(REWRITE)
    response = decide(client, first, second["suggestions"][0], "accepted")
    assert response.status_code == 404


def test_the_free_stand_in_ai_works_end_to_end(client, worker, resume):
    response = begin(client, resume, add_job(client))
    worker.run_all()
    tailoring = get(client, response.json()["tailoring_id"])
    assert tailoring["status"] == "ready"
    assert tailoring["coverage"]["total"] >= 2 and tailoring["suggestions"]
    assert apply(client, tailoring).status_code == 201
