"""Make preview.pdf and thumbnail.png for each built-in template. Run after changing a template.

python -m scripts.build_template_previews
"""

import uuid

from app.config import Settings
from app.content.models import ResumeContent
from app.documents.pdf import first_page_image
from app.latex.compile import LocalCompiler, find_pdflatex
from app.latex.render import render_resume
from app.templates import BUILTIN


def new() -> str:
    return str(uuid.uuid4())


def bullets(*texts: str) -> list[dict]:
    return [{"id": new(), "text": text, "hidden": False} for text in texts]


def entry(title, organization, location, start, end, note=None, lines=()):
    return {
        "id": new(), "hidden": False, "title": title, "organization": organization, "location": location,
        "start_date": start, "end_date": end, "is_current": end is None and start is not None,
        "date_text": None, "url": None, "note": note, "bullets": bullets(*lines),
    }  # fmt: skip


SAMPLE = {
    "schema_version": 1,
    "basics": {
        "full_name": "Asha Rao",
        "headline": "Backend Developer",
        "email": "asha@example.com",
        "phone": "+91 00000 00000",
        "location": "Pune, India",
        "links": [{"id": new(), "label": "github.com/example", "url": "https://github.com/example"}],
    },
    "sections": [
        {
            "id": new(), "type": "summary", "title": "Summary", "hidden": False,
            "text": "Backend developer with five years of experience building **Python** services for payments "
            "and logistics, from first design to running them in production.",
        },
        {
            "id": new(), "type": "experience", "title": "Experience", "hidden": False,
            "entries": [
                entry("Senior Software Engineer", "Brightpath Systems", "Pune", "2023-07", None, None, (
                    "Designed the order service in **FastAPI** and **PostgreSQL**, handling 2M requests a day",
                    "Cut the slowest checkout queries from 900 ms to 120 ms by redesigning two indexes",
                    "Mentored three junior engineers and ran the weekly design review",
                )),
                entry("Software Engineer", "Harbor Freight Tech", "Mumbai", "2021-06", "2023-06", None, (
                    "Built the tracking API used by 40 partner companies",
                    "Moved nightly batch jobs to a queue, which reduced failures by 70%",
                )),
            ],
        },
        {
            "id": new(), "type": "projects", "title": "Projects", "hidden": False,
            "entries": [
                entry("Ledger CLI", None, None, "2022", None, "Python, SQLite", (
                    "Open-source command line tool for personal accounts with 300 users",
                )) | {"is_current": False},
            ],
        },
        {
            "id": new(), "type": "education", "title": "Education", "hidden": False,
            "entries": [entry("B.Tech, Computer Science", "Example Institute of Technology", "Nagpur",
                              "2017", "2021", "CGPA 8.6")],
        },
        {
            "id": new(), "type": "skills", "title": "Skills", "hidden": False,
            "groups": [
                {"id": new(), "name": "Languages", "skills": ["Python", "SQL", "Go"], "hidden": False},
                {"id": new(), "name": "Tools", "skills": ["FastAPI", "PostgreSQL", "Docker", "AWS"],
                 "hidden": False},
            ],
        },
    ],
}  # fmt: skip


def main() -> None:
    compiler = LocalCompiler(find_pdflatex(Settings().pdflatex_path), timeout=90)
    for template in BUILTIN.values():
        made = render_resume(ResumeContent.model_validate(SAMPLE), template, compiler)
        template.preview.write_bytes(made.pdf)
        template.thumbnail.write_bytes(first_page_image(made.pdf))
        print(template.slug, made.page_count, "page(s)", made.warnings or "")


if __name__ == "__main__":
    main()
