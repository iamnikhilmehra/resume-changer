"""Ways someone might try to misuse the app. Most of these came from a security review."""

import re

import pytest
from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from sqlalchemy import text

from app.ai.base import AIRefused
from app.documents.convert import LibreOffice, find_converter
from app.documents.upload import check_upload
from app.errors import ApiError
from app.tasks import queue
from app.tasks.worker import Worker
from tests import docx_samples
from tests.conftest import PASSWORD, error_code
from tests.docx_samples import rewrite_zip, save
from tests.samples import sample, uid
from tests.test_accounts import SIGNUP, FakeGoogle, google_round_trip, login
from tests.test_imports import FailingAI, get, start
from tests.test_resumes import create
from tests.test_resumes import save as save_resume
from tests.test_tailoring import ScriptedAI, add_job, begin, draft
from tests.test_tailoring import get as get_tailoring


@pytest.fixture
def worker(ctx):
    return Worker(ctx)


def links(mailer):
    return [m[1] for mail in mailer.sent if (m := re.search(r"token=([\w-]+)", mail.text))]


def verify(client, token, password=PASSWORD):
    return client.post("/auth/verify-email", json={"token": token, "password": password})


# --- taking over an account before it is confirmed


def test_someone_who_signs_up_after_you_cannot_get_into_your_account(people, mailer):
    """Both links arrive in the owner's mailbox and look the same."""
    owner, attacker = people.new_client(), people.new_client()
    owner.post("/auth/signup", json=SIGNUP)
    attacker.post("/auth/signup", json={**SIGNUP, "name": "Mallory", "password": "attacker password"})
    own_link, attackers_link = links(mailer)

    wrong = verify(owner, attackers_link)
    assert (wrong.status_code, error_code(wrong)) == (401, "invalid_credentials")
    assert owner.get("/me").status_code == 401

    assert verify(owner, own_link).status_code == 200
    assert owner.get("/me").json()["user"]["name"] == "Asha Rao"
    assert error_code(login(attacker, password="attacker password")) == "invalid_credentials"
    assert error_code(verify(attacker, attackers_link, "attacker password")) == "link_expired"


def test_confirming_needs_the_password(anonymous, mailer):
    anonymous.post("/auth/signup", json=SIGNUP)
    response = anonymous.post("/auth/verify-email", json={"token": links(mailer)[0]})
    assert list(response.json()["error"]["fields"]) == ["password"]


def test_a_mistyped_password_does_not_use_up_the_link(anonymous, mailer):
    anonymous.post("/auth/signup", json=SIGNUP)
    assert verify(anonymous, links(mailer)[0], "not the password").status_code == 401
    assert verify(anonymous, links(mailer)[0]).status_code == 200


def test_passwords_cannot_be_guessed_through_the_link(anonymous, mailer):
    anonymous.post("/auth/signup", json=SIGNUP)
    codes = [verify(anonymous, links(mailer)[0], f"guess number {n}").status_code for n in range(11)]
    assert codes == [401] * 10 + [429]


def test_a_resent_link_works_with_the_same_password(anonymous, mailer):
    anonymous.post("/auth/signup", json=SIGNUP)
    anonymous.post("/auth/resend-verification", json={"email": SIGNUP["email"]})
    assert verify(anonymous, links(mailer)[-1]).status_code == 200


def test_resetting_the_password_ends_unconfirmed_sign_ups(people, mailer):
    owner, attacker = people.new_client(), people.new_client()
    attacker.post("/auth/signup", json={**SIGNUP, "password": "attacker password"})
    owner.post("/auth/forgot-password", json={"email": SIGNUP["email"]})
    attackers_link, reset_link = links(mailer)
    owner.post("/auth/reset-password", json={"token": reset_link, "password": "the owners phrase"})
    assert login(owner, password="the owners phrase").status_code == 200
    assert error_code(verify(attacker, attackers_link, "attacker password")) == "link_expired"


# --- Google


def test_a_reassigned_address_does_not_open_the_old_account(people, ctx):
    """Companies hand an old employee's address to a new one. Google's sub is different; the email is not."""
    first, second = people.new_client(), people.new_client()
    google_round_trip(first, ctx, FakeGoogle(sub="google-old"))
    done = google_round_trip(second, ctx, FakeGoogle(sub="google-new"))
    assert done.headers["location"].endswith("/login?error=google_failed")
    assert second.get("/me").status_code == 401


def test_the_same_google_account_is_recognised_after_its_address_changes(people, ctx):
    first, again = people.new_client(), people.new_client()
    google_round_trip(first, ctx, FakeGoogle(sub="google-1", email="asha@gmail.com"))
    google_round_trip(again, ctx, FakeGoogle(sub="google-1", email="asha.new@gmail.com"))
    assert again.get("/me").json()["user"]["id"] == first.get("/me").json()["user"]["id"]


@pytest.mark.parametrize("has_account", [True, False])
def test_an_address_google_does_not_run_is_not_trusted(people, anonymous, ctx, has_account):
    """For such an address, Google only knows that it was confirmed once, perhaps years ago."""
    if has_account:
        people.sign_up("asha@example.com")
    done = google_round_trip(anonymous, ctx, FakeGoogle(email="asha@example.com"))
    assert done.headers["location"].endswith("/login?error=google_failed")
    assert anonymous.get("/me").status_code == 401


def test_a_company_address_run_by_google_is_trusted(anonymous, ctx):
    google_round_trip(anonymous, ctx, FakeGoogle(email="asha@example.com", hd="example.com"))
    assert anonymous.get("/me").status_code == 200


# --- using our mail to reach strangers


@pytest.mark.parametrize(
    "name",
    ["You won!\n\nhttp://evil.example", "Visit www.evil.example", "https://evil.example", "a <b>", "x@evil.example"],
)
def test_names_cannot_carry_a_message(anonymous, mailer, name):
    response = anonymous.post("/auth/signup", json={**SIGNUP, "name": name})
    assert list(response.json()["error"]["fields"]) == ["name"]
    assert mailer.sent == []


@pytest.mark.parametrize("name", ["Asha Rao", "Dr. A.P.J. O'Neill-Sørensen, PhD", "नेहा शर्मा", "李小龙"])
def test_real_names_are_accepted(anonymous, name):
    assert anonymous.post("/auth/signup", json={**SIGNUP, "name": name}).status_code == 202


def test_mail_to_an_unconfirmed_address_holds_nothing_the_sender_wrote(anonymous, mailer):
    anonymous.post("/auth/signup", json={**SIGNUP, "name": "Unmistakable Wording"})
    assert "Unmistakable" not in mailer.sent[-1].text + mailer.sent[-1].subject


# --- free use of the AI


def used(client, kind):
    return client.get("/me").json()["usage"][kind]["used"]


def test_deleting_an_upload_while_it_is_read_does_not_give_the_allowance_back(client, ctx, worker):
    import_id = start(client)

    class DeletedMeanwhile:
        def read_resume(self, source):
            client.delete(f"/imports/{import_id}")
            from app.ai.fake import FakeAI

            return FakeAI().read_resume(source)

    ctx.ai = DeletedMeanwhile()
    worker.run_all()
    assert used(client, "imports") == 1


def test_deleting_a_resume_while_it_is_tailored_does_not_give_the_allowance_back(client, ctx, worker):
    resume = create(client, client.get("/templates").json()["items"][0]["id"])

    class DeletedMeanwhile(ScriptedAI):
        def suggest(self, *args):
            client.delete(f"/resumes/{resume['id']}")
            return super().suggest(*args)

    ctx.ai = DeletedMeanwhile()
    begin(client, resume, add_job(client))
    worker.run_all()
    assert used(client, "tailorings") == 1


def test_failures_cannot_be_repeated_for_free_without_end(client, ctx, worker):
    ctx.settings.monthly_imports = 100
    ctx.ai = FailingAI(AIRefused("no"))
    for _ in range(8):
        start(client)
        worker.run_all()
    assert used(client, "imports") == 3, "five are given back, the rest count"


# --- hiding an invented fact from the checks


@pytest.fixture
def suggest(client, ctx, worker):
    def run(*drafts, change=None):
        resume = create(client, client.get("/templates").json()["items"][0]["id"])
        content = sample()
        if change:
            change(content)
        save_resume(client, resume, content)
        ctx.ai = ScriptedAI(drafts)
        tailoring_id = begin(client, resume, add_job(client)).json()["tailoring_id"]
        worker.run_all()
        return get_tailoring(client, tailoring_id)["suggestions"]

    return run


@pytest.mark.parametrize(
    "after",
    [
        "Worked on **Postgre**SQL performance",
        "Worked on Post*gre*SQL performance",
        "Worked on ＰｏｓｔｇｒｅＳＱＬ performance",
        "Cut costs by **4**0%",
        "Cut costs by ４０%",
    ],
)
def test_marks_and_lookalike_letters_do_not_hide_a_new_fact(suggest, after):
    [suggestion] = suggest(draft(after=after))
    assert suggestion["flags"], after


def wrote_javascript(content):
    content["sections"][1]["entries"][0]["bullets"][0]["text"] = (
        "Wrote JavaScript for Google Maps in R&D, the team's lab"
    )


@pytest.mark.parametrize("skill", ["Java", "Script", "Go", "S", "R", "D"])
def test_part_of_a_word_is_not_proof_of_a_skill(suggest, skill):
    [suggestion] = suggest(draft("add_skill", "g1", after=skill), change=wrote_javascript)
    assert [f["code"] for f in suggestion["flags"]] == ["new_skill"]


@pytest.mark.parametrize("skill", ["JavaScript", "Google Maps"])
def test_a_whole_word_is_proof_of_a_skill(suggest, skill):
    [suggestion] = suggest(draft("add_skill", "g1", after=skill), change=wrote_javascript)
    assert suggestion["flags"] == []


# --- work that kills the worker


def test_work_that_keeps_killing_workers_is_given_up(client, ctx, worker):
    import_id = start(client)
    for _ in range(6):
        queue.claim(ctx.sessions)  # a worker takes it and dies
        with ctx.engine.begin() as connection:
            connection.execute(
                text("UPDATE tasks SET heartbeat_at = now() - interval '5 minutes' WHERE status = 'running'")
            )
        worker.recover_stale()
    with ctx.engine.begin() as connection:
        status, attempts = connection.execute(text("SELECT status, attempts FROM tasks")).one()
    assert (status, attempts) == ("failed", 3)
    item = get(client, import_id)
    assert (item["status"], item["error"]["code"]) == ("failed", "server_error")


# --- Word files that make the server fetch something


def with_external(kind: str, body: str) -> bytes:
    """A Word file with an outside link that is used by `body`."""
    document = Document()
    document.add_paragraph("Experience")
    rel = document.part.relate_to("http://internal.example/secret", kind, is_external=True)
    document.paragraphs[0]._p.append(parse_xml(body.format(ns=nsdecls("w", "r", "a"), rel=rel)))
    return save(document)


HYPERLINK = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink"


def refused(data) -> bool:
    try:
        check_upload("cv.docx", data)
    except ApiError as error:
        return error.code == "unsupported_file"
    return False


def test_a_picture_cannot_pretend_to_be_a_link():
    assert refused(with_external(HYPERLINK, '<w:r {ns}><w:drawing><a:blip r:link="{rel}"/></w:drawing></w:r>'))


def test_links_people_click_are_still_fine():
    body = '<w:hyperlink {ns} r:id="{rel}"><w:r><w:t>site</w:t></w:r></w:hyperlink>'
    assert not refused(with_external(HYPERLINK, body))
    assert not refused(
        with_external(HYPERLINK, '<w:r {ns}><w:drawing><a:hlinkClick r:id="{rel}"/></w:drawing></w:r>')
    )


def field(instruction: str) -> bytes:
    """A field whose instruction is cut into two runs, as Word often does."""
    document = Document()
    p = document.add_paragraph("Experience")
    half = len(instruction) // 2
    for xml in (
        '<w:fldChar w:fldCharType="begin"/>',
        f'<w:instrText xml:space="preserve">{instruction[:half]}</w:instrText>',
        f'<w:instrText xml:space="preserve">{instruction[half:]}</w:instrText>',
        '<w:fldChar w:fldCharType="end"/>',
    ):
        p._p.append(parse_xml(f"<w:r {nsdecls('w')}>{xml}</w:r>"))
    return save(document)


@pytest.mark.parametrize(
    "instruction",
    [
        ' INCLUDEPICTURE "http://internal.example/x.png" ',
        " includetext C:\\\\secret.txt ",
        " LINK Excel.Sheet C:\\\\x.xls ",
        " DDEAUTO cmd x ",
        " IMPORT c:\\\\x.png ",
    ],
)
def test_fields_that_fetch_are_refused(instruction):
    assert refused(field(instruction))


@pytest.mark.parametrize("instruction", [' HYPERLINK "https://example.com" ', " PAGE ", " NUMPAGES ", " DATE "])
def test_ordinary_fields_are_fine(instruction):
    assert not refused(field(instruction))


def test_a_simple_field_is_checked_too():
    document = Document()
    xml = f'<w:fldSimple {nsdecls("w")} w:instr=" INCLUDEPICTURE http://x "><w:r><w:t>x</w:t></w:r></w:fldSimple>'
    document.add_paragraph("Experience")._p.append(parse_xml(xml))
    assert refused(save(document))


@pytest.mark.parametrize(
    "attribute",
    [
        'src="http://internal.example/x.png"',
        'src="\\\\internal\\share\\x.png"',
        'xmlns:o="urn:schemas-microsoft-com:office:office" o:href="file:///C:/secret.png"',
    ],
)
def test_old_drawings_cannot_hold_an_address(attribute):
    document = Document()
    drawing = f'<w:pict xmlns:v="urn:schemas-microsoft-com:vml"><v:imagedata {attribute}/></w:pict>'
    document.add_paragraph("Experience")._p.append(parse_xml(f"<w:r {nsdecls('w')}>{drawing}</w:r>"))
    assert refused(save(document))


def test_the_check_covers_headers_too():
    data = docx_samples.resume_docx()
    name = "word/header1.xml"
    bad = '<w:p><w:fldSimple w:instr="INCLUDEPICTURE http://x"><w:r><w:t>x</w:t></w:r></w:fldSimple></w:p></w:hdr>'
    assert refused(rewrite_zip(data, change={name: lambda b: b.replace(b"</w:hdr>", bad.encode())}))


def test_a_converted_doc_file_is_checked_before_it_is_used(client, ctx, worker):
    class Converter:
        def convert(self, data, source, target):
            return docx_samples.docx_with_macros()

    ctx.converter = Converter()
    import_id = start(client)
    with ctx.engine.begin() as connection:
        connection.execute(text("UPDATE imports SET source_kind = 'doc'"))
    worker.run_all()
    item = get(client, import_id)
    assert (item["status"], item["error"]["code"]) == ("failed", "unsupported_file")


def test_production_does_not_convert_files_unless_told_it_is_isolated(settings):
    settings = settings.model_copy(update={"env": "production", "soffice_path": "soffice"})
    assert find_converter(settings) is None
    assert find_converter(settings.model_copy(update={"converter_is_isolated": True})) is not None
    assert find_converter(settings.model_copy(update={"env": "development"})) is not None


def test_libreoffice_is_told_not_to_fetch_or_run_anything(tmp_path):
    profile = LibreOffice("soffice").prepare_profile(tmp_path)
    written = (profile / "user" / "registrymodifications.xcu").read_text(encoding="utf-8")
    for setting in ("BlockUntrustedRefererLinks", "DisableMacrosExecution", "MacroSecurityLevel"):
        assert setting in written


# --- a null character, which the database cannot store


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("POST", "/auth/signup", {**SIGNUP, "email": "a\x00b@example.com"}),
        ("POST", "/auth/login", {"email": "a\x00b@example.com", "password": "x"}),
        ("POST", "/auth/verify-email", {"token": "a\x00b", "password": "x"}),
        ("POST", "/auth/forgot-password", {"email": "a@exam\x00ple.com"}),
        ("PATCH", "/me", {"name": "A\x00B"}),
        ("POST", "/resumes", {"title": "A\x00B", "template_id": uid("nope")}),
        ("POST", "/job-descriptions", {"text": "x" * 300, "source_url": "https://x.example/\x00"}),
        ("POST", "/job-descriptions", {"text": "x" * 300 + "\x00", "company": "A\x00B"}),
    ],
)
def test_a_null_character_never_crashes_the_server(client, method, path, body):
    assert client.request(method, path, json=body).status_code < 500


def test_a_null_character_in_a_title_is_replaced(client):
    template_id = client.get("/templates").json()["items"][0]["id"]
    assert create(client, template_id, "My\x00resume")["title"] == "My resume"


def test_a_null_character_in_a_resume_link_is_refused(client):
    resume = create(client, client.get("/templates").json()["items"][0]["id"])
    content = sample()
    content["basics"]["links"][0]["url"] = "https://x.example/\x00"
    assert error_code(save_resume(client, resume, content)) == "validation_error"
