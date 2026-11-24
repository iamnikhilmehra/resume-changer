"""Turning what the AI read into fields, and catching what it got wrong."""

import pytest

from app import facts, importing
from app.ai.schemas import (
    ExtractedBasics,
    ExtractedEntry,
    ExtractedGroup,
    ExtractedLink,
    ExtractedResume,
    ExtractedSection,
)
from app.content.models import ResumeContent
from app.documents.docx_reader import read_docx
from tests import docx_samples

SOURCE = """Asha Rao
asha@example.com | +91 98765 43210 | Pune, India
Experience
Software Engineer, Brightpath Systems Jul 2023 – Present
Built the order service in FastAPI, handling 2M requests a day
Worked on database performance
Skills
Languages: Python, SQL"""


def entry(**changes) -> ExtractedEntry:
    values = {
        "title": "Software Engineer",
        "organization": "Brightpath Systems",
        "location": "",
        "start_date": "2023-07",
        "end_date": "",
        "is_current": True,
        "date_text": "",
        "url": "",
        "note": "",
        "bullets": ["Built the order service in **FastAPI**, handling 2M requests a day"],
        "unsure": [],
    }
    return ExtractedEntry(**(values | changes))


def section(kind="experience", title="Experience", text="", entries=(), groups=()) -> ExtractedSection:
    return ExtractedSection(type=kind, title=title, text=text, entries=list(entries), groups=list(groups))


def extracted(*sections, **basics) -> ExtractedResume:
    values = {
        "full_name": "Asha Rao",
        "headline": "",
        "email": "asha@example.com",
        "phone": "+91 98765 43210",
        "location": "Pune, India",
        "links": [],
        "unsure": [],
    }
    return ExtractedResume(
        basics=ExtractedBasics(**(values | basics)), sections=list(sections) or [section(entries=[entry()])],
        questions=[],
    )  # fmt: skip


def flags_for(result: ExtractedResume, source: str | None = SOURCE):
    content = importing.build_content(result)
    return content, importing.find_flags(content, result, source)


def messages(result, source=SOURCE):
    return [(f["reason"], f["target"]["field"], f["message"]) for f in flags_for(result, source)[1]]


# --- building fields


def test_empty_answers_become_empty_fields():
    content = importing.build_content(extracted(headline="", phone=""))
    assert content.basics.headline is None and content.basics.phone is None


def test_a_clean_reading_has_no_flags():
    assert messages(extracted()) == []


@pytest.mark.parametrize("value", ["July 2023", "2023-7", "2023-13", "unknown", "07/2023"])
def test_dates_in_another_form_are_kept_as_text_not_lost(value):
    content = importing.build_content(extracted(section(entries=[entry(start_date=value)])))
    made = content.sections[0].entries[0]
    assert made.start_date is None
    assert value in made.date_text


def test_a_current_job_never_has_an_end_date():
    content = importing.build_content(extracted(section(entries=[entry(end_date="2024-01")])))
    assert content.sections[0].entries[0].end_date is None


def test_unsafe_or_bare_links_are_fixed_or_dropped():
    links = [
        ExtractedLink(label="Site", url="example.com/me"),
        ExtractedLink(label="Bad", url="javascript:alert(1)"),
        ExtractedLink(label="", url="https://github.com/example"),
    ]
    made = importing.build_content(extracted(links=links)).basics.links
    assert [(k.label, k.url) for k in made] == [
        ("Site", "https://example.com/me"),
        ("github.com/example", "https://github.com/example"),
    ]


def test_a_very_long_answer_is_cut_to_the_limits_and_flagged():
    result = extracted(section(entries=[entry(bullets=["word " * 200] + ["Short one"] * 30)]))
    content, flags = flags_for(result, None)
    bullets = content.sections[0].entries[0].bullets
    assert len(bullets) == 20 and len(bullets[0].text) <= 600
    assert any("too long" in f["message"] for f in flags)


def test_marks_do_not_leak_into_fields_that_are_plain_text():
    result = extracted(
        section(title="**Experience**", entries=[entry(title="**Software Engineer**", organization="*Brightpath*")]),
        section("skills", "Skills", groups=[ExtractedGroup(name="**Languages**", skills=["**Python**", "C*"])]),
        full_name="**Asha Rao**",
    )
    content = importing.build_content(result)
    job = content.sections[0]
    assert (content.basics.full_name, job.title) == ("Asha Rao", "Experience")
    assert (job.entries[0].title, job.entries[0].organization) == ("Software Engineer", "Brightpath")
    assert "**FastAPI**" in job.entries[0].bullets[0].text
    group = content.sections[1].groups[0]
    assert (group.name, group.skills) == ("Languages", ["Python", "C*"])


def test_the_result_is_always_valid_content():
    odd = extracted(
        section("summary", "", text="Line one\nLine two"),
        section("skills", "Skills", groups=[ExtractedGroup(name="", skills=["", "Python", "x" * 300])]),
        section("custom", "Misc", entries=[entry(title="", organization="", bullets=["", "  "])]),
        *[section("custom", f"S{n}") for n in range(30)],
    )
    content = importing.build_content(odd)
    assert ResumeContent.model_validate(content.to_json()) == content


# --- flags


def test_words_that_are_not_in_the_file_are_flagged():
    invented = entry(bullets=["Led a team of twelve engineers across three countries"])
    found = messages(extracted(section(entries=[invented])))
    assert found and found[0][0] == "unsure"
    assert "could not find these words" in found[0][2]


def test_an_invented_employer_is_flagged():
    found = messages(extracted(section(entries=[entry(organization="Globex")])))
    assert ("unsure", "organization") in [(r, f) for r, f, _ in found]


def test_a_year_that_is_not_in_the_file_is_flagged():
    found = messages(extracted(section(entries=[entry(start_date="2019-07")])))
    assert ("unsure", "start_date") in [(r, f) for r, f, _ in found]


def test_flags_point_at_the_right_place():
    content, flags = flags_for(extracted(section(entries=[entry(organization="Globex")])))
    made = content.sections[0]
    assert flags[0]["target"] == {
        "section_id": str(made.id),
        "entry_id": str(made.entries[0].id),
        "bullet_id": None,
        "group_id": None,
        "field": "organization",
    }


def test_a_missing_name_and_contact_are_flagged():
    found = messages(extracted(full_name="", email="", phone=""))
    assert [(r, f) for r, f, _ in found] == [("missing", "full_name"), ("missing", "email")]


def test_a_job_without_dates_is_flagged():
    found = messages(extracted(section(entries=[entry(start_date="", is_current=False)])))
    assert ("missing", "start_date") in [(r, f) for r, f, _ in found]


def test_what_the_ai_was_unsure_about_is_flagged():
    found = messages(extracted(section(entries=[entry(unsure=["location"])])))
    assert ("unsure", "location") in [(r, f) for r, f, _ in found]


def test_a_scanned_file_without_text_is_flagged_once_not_per_line():
    found = messages(extracted(), source="")
    assert len(found) == 1 and found[0][0] == "unsure" and "picture" in found[0][2]


# --- resumes written from a summary


def test_facts_that_were_not_in_the_summary_are_flagged():
    result = extracted(section(entries=[entry(bullets=["Cut costs by 40% using Kubernetes"])]))
    content = importing.build_content(result)
    flags = importing.find_summary_flags(
        content, result, "I am a software engineer at Brightpath Systems since July 2023"
    )
    text = " ".join(f["message"] for f in flags)
    assert "40%" in text and "Kubernetes" in text


def test_the_ais_questions_become_flags():
    result = extracted()
    result.questions.append("Which university did you attend?")
    flags = importing.find_summary_flags(importing.build_content(result), result, SOURCE)
    assert ("missing", "Which university did you attend?") in [(f["reason"], f["message"]) for f in flags]


# --- facts


@pytest.mark.parametrize(
    ("before", "after", "new"),
    [
        ("Handled 2M requests", "Handled 2 million requests", []),
        ("Saved 1,000 hours", "Saved 1000 hours", []),
        ("Cut time by 40 percent", "Cut time by 40%", []),
        ("Three engineers", "Mentored 3 engineers", []),
        ("Saved Rs 5 lakh", "Saved Rs 500,000", []),
        ("40 partner companies", "Improved it by 40%", ["40%"]),
        ("Improved speed", "Improved speed by 3x", ["3x"]),
        ("In 2023", "In 2024", ["2024"]),
    ],
)
def test_new_numbers(before, after, new):
    assert [f.text for f in facts.new_numbers(after, before)] == new


@pytest.mark.parametrize(
    ("before", "after", "keywords", "new"),
    [
        ("Built APIs with python", "Built Python APIs", [], []),
        ("Built APIs", "Built APIs in FastAPI", [], ["FastAPI"]),
        ("Used the cloud", "Deployed on Google Cloud", [], ["Google Cloud"]),
        ("Wrote queries", "Optimized queries with postgresql", ["PostgreSQL"], ["postgresql"]),
        ("Node services", "Node.js services", [], ["Node.js"]),
        ("Used C", "Used C++", [], ["C++"]),
        ("Ran the demo", "Organized the weekly demo", [], []),
        ("Used REST", "Designed REST APIs", [], ["APIs"]),
        ("Worked with API", "Designed APIs", [], []),
    ],
)
def test_new_terms(before, after, keywords, new):
    assert [f.text for f in facts.new_terms(after, before, keywords)] == new


@pytest.mark.parametrize(
    ("before", "after", "new"),
    [
        ("Worked on the API", "Led the API work", ["Led"]),
        ("Led the API work", "Led the API redesign", []),
        ("Was leading a team", "Led a team", []),
        ("Worked on the API", "Built the API", []),
        ("Helped juniors", "Mentored juniors", ["Mentored"]),
    ],
)
def test_bigger_claims(before, after, new):
    assert [f.text for f in facts.bigger_claims(after, before)] == new


# --- finding where text sits in a Word file


def word_import():
    paragraphs = read_docx(docx_samples.resume_docx())
    result = extracted(
        section("summary", "Summary", text="Backend developer with three years of experience in Python services."),
        section(entries=[entry(bullets=[
            "Built the order service in **FastAPI**, handling 2M requests a day",
            "Worked on database performance",
            "Organised the team's weekly demo",
        ])]),
        section("skills", "Skills", groups=[
            ExtractedGroup(name="Languages", skills=["Python", "SQL"]),
            ExtractedGroup(name="Tools", skills=["FastAPI", "Docker"]),
        ]),
    )  # fmt: skip
    content = importing.build_content(result)
    return paragraphs, content, importing.map_to_paragraphs(content, paragraphs)


def test_bullets_and_fields_are_matched_to_their_paragraphs():
    paragraphs, content, places = word_import()
    by_place = {p.place: p.text for p in paragraphs}
    job = content.sections[1].entries[0]
    assert by_place[places[f"{job.bullets[1].id}:text"]] == "Worked on database performance"
    assert "Brightpath Systems" in by_place[places[f"{job.id}:organization"]]
    assert by_place[places[f"{content.sections[1].id}:title"]] == "Experience"
    assert by_place[places["basics:full_name"]] == "Asha Rao"
    assert by_place[places[f"{content.sections[2].groups[0].id}:skills"]] == "Python, SQL"


def test_a_file_whose_text_is_found_can_keep_its_look():
    _, content, places = word_import()
    assert importing.keep_look_problem(content, places) is None


def test_a_file_whose_text_is_mostly_not_found_cannot():
    _, content, _ = word_import()
    assert "could not match" in importing.keep_look_problem(content, {})


def test_the_same_words_twice_are_matched_in_order():
    paragraphs, content, places = word_import()
    job = content.sections[1].entries[0]
    assert len({places[f"{b.id}:text"] for b in job.bullets}) == 3
