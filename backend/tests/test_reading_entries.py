"""How the stand-in reader splits text from a PDF into entries, when every line is cut where the page ended."""

import pytest

from app.ai.base import ResumeSource
from app.ai.fake import FakeAI

RESUME = """Asha Rao
EXPERIENCE
Software Engineer | Northwind Analytics, Pune June 2024 – Present
Data Hub: ETL platform for enterprise clients
• Split the monolith into services and microfrontends, with CI/CD; tripled how often the team could
deploy.
• Owned live-site support for a US client, fixing production issues; added tracing that cut MTTR
35%.
Model Lab: ML platform on Kubernetes
• Moved training jobs to a worker queue, cutting p95 latency from 15s to under 300ms.
Developer Intern | Innovation Cell, Education Board, New Delhi Jan 2024 – June 2024
• Cut query time 40% with indexing.
PROJECTS
The Corner Store | E-Commerce Platform (React, Node.js, MongoDB, Redis) Feb 2025
• Built and deployed the store on AWS with Docker; sub-2-second loads.
EDUCATION
B.Tech, Computer Science | City Institute of Technology, New Delhi | GPA: 9.1 / 10 2020 – 2024
HONORS AND ACHIEVEMENTS
• Code Sprint: Global Rank 43 (Apr 2022) | Summer School: selected from 25,000+ applicants (Jul 2023)
• Hackathon: All India Rank 289 (Oct 2022) | CodeJam: Global Rank 1584 (Mar 2024) | Kickstart: Global Rank
2424 (Aug 2022)
"""


def read(text: str):
    return {section.type: section for section in FakeAI().read_resume(ResumeSource(text=text)).value.sections}


def summary_of(entry) -> dict:
    fields = ("title", "organization", "location", "start_date", "end_date", "is_current", "note")
    return {name: getattr(entry, name) for name in fields} | {"bullets": len(entry.bullets)}


def test_a_heading_made_of_two_known_names_starts_a_section():
    sections = read(RESUME)
    assert list(sections) == ["experience", "projects", "education", "awards"]
    assert sections["awards"].title == "HONORS AND ACHIEVEMENTS"
    [degree] = sections["education"].entries
    assert degree.note == "GPA: 9.1 / 10"
    assert degree.bullets == []


def test_a_date_on_the_wrapped_end_of_a_bullet_stays_in_the_bullet():
    [awards] = read(RESUME)["awards"].entries
    assert awards.bullets[-1] == (
        "Hackathon: All India Rank 289 (Oct 2022) | CodeJam: Global Rank 1584 (Mar 2024) | Kickstart: Global Rank "
        "2424 (Aug 2022)"
    )
    assert len(awards.bullets) == 2


def test_wrapped_bullets_are_joined_and_a_new_heading_is_not():
    job, platform, internship = read(RESUME)["experience"].entries
    assert job.bullets == [
        "Split the monolith into services and microfrontends, with CI/CD; tripled how often the team could deploy.",
        "Owned live-site support for a US client, fixing production issues; added tracing that cut MTTR 35%.",
    ]
    assert summary_of(platform) == {
        "title": "Model Lab: ML platform on Kubernetes", "organization": "", "location": "", "start_date": "",
        "end_date": "", "is_current": False, "note": "", "bullets": 1,
    }  # fmt: skip
    assert internship.bullets == ["Cut query time 40% with indexing."]


def test_a_heading_line_is_split_at_its_bars_and_not_inside_brackets():
    sections = read(RESUME)
    job, _, internship = sections["experience"].entries
    [project] = sections["projects"].entries
    [degree] = sections["education"].entries
    assert summary_of(job) == {
        "title": "Software Engineer", "organization": "Northwind Analytics", "location": "Pune",
        "start_date": "2024-06", "end_date": "", "is_current": True,
        "note": "Data Hub: ETL platform for enterprise clients", "bullets": 2,
    }  # fmt: skip
    assert (internship.title, internship.organization, internship.location) == (
        "Developer Intern",
        "Innovation Cell",
        "Education Board, New Delhi",
    )
    assert (internship.start_date, internship.end_date) == ("2024-01", "2024-06")
    assert (project.title, project.organization, project.start_date) == (
        "The Corner Store",
        "E-Commerce Platform (React, Node.js, MongoDB, Redis)",
        "2025-02",
    )
    assert (degree.title, degree.organization, degree.location) == (
        "B.Tech, Computer Science",
        "City Institute of Technology",
        "New Delhi",
    )
    assert (degree.start_date, degree.end_date) == ("2020", "2024")


@pytest.mark.parametrize(
    ("text", "titles", "bullets"),
    [
        ("Engineer, Acme 2021 – 2023\n• Built the order service\nAnalyst, Beta 2019 – 2021\n• Ran the weekly demo",
         ["Engineer", "Analyst"], [["Built the order service"], ["Ran the weekly demo"]]),
        ("Engineer, Acme 2021 – 2023\n• Built the pipelines with\nReact and Node",
         ["Engineer"], [["Built the pipelines with React and Node"]]),
        ("Engineer, Acme (2021 – 2023)\n• Built the order service",
         ["Engineer"], [["Built the order service"]]),
    ],
    ids=["bullets without full stops", "a wrap that starts with a capital", "dates in brackets"],
)  # fmt: skip
def test_entries_after_bullets(text, titles, bullets):
    entries = read(f"Asha Rao\nExperience\n{text}")["experience"].entries
    assert [e.title for e in entries] == titles
    assert [e.bullets for e in entries] == bullets
    assert entries[0].organization == "Acme"
    assert (entries[0].start_date, entries[0].end_date) == ("2021", "2023")


@pytest.mark.parametrize(
    ("line", "kind"),
    [
        ("HONORS AND ACHIEVEMENTS", "awards"),
        ("Awards & Honours", "awards"),
        ("Projects and Publications", "projects"),
        ("Professional Experience", "experience"),
        ("Python and SQL", None),
    ],
)
def test_headings(line, kind):
    sections = read(f"Asha Rao\nSummary\nBuilds things.\n{line}\n• One thing")
    assert (list(sections)[1:] or [None]) == [kind]
