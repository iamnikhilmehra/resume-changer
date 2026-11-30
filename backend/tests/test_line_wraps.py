"""Text read from a PDF comes line by line, as it was laid out on the page. Those breaks are not the writer's."""

import pytest

from app import importing
from app.ai.base import ResumeSource
from app.ai.fake import FakeAI
from app.content.models import ResumeContent
from app.latex.compile import LocalCompiler, find_pdflatex
from app.latex.render import render_resume
from app.tasks.worker import Worker
from app.templates import BUILTIN
from tests.test_imports import get, start

WRAPPED = (
    "Full stack engineer with five years of experience building data products for large clients. Builds backends in\n"
    "Python and frontends in React, deploys them with Docker on Azure and AWS, and builds the data\n"
    "pipelines behind them. Works with data scientists to take models into production\n"
    "on real projects."
)
JOINED = (
    "Full stack engineer with five years of experience building data products for large clients. Builds backends in "
    "Python and frontends in React, deploys them with Docker on Azure and AWS, and builds the data "
    "pipelines behind them. Works with data scientists to take models into production "
    "on real projects."
)


# --- the summary


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (WRAPPED, JOINED),
        ("One line only.", "One line only."),
        ("First paragraph, which is long enough to wrap onto the next line\nof the page.\n\nSecond paragraph.",
         "First paragraph, which is long enough to wrap onto the next line of the page.\nSecond paragraph."),
        ("Backend engineer.\nI design the APIs and the data pipelines behind large products for clients in many countries.",
         "Backend engineer.\nI design the APIs and the data pipelines behind large products for clients in many countries."),
        ("• Built the order service\n• Ran the weekly demo", "• Built the order service\n• Ran the weekly demo"),
        ("- Built the order service\n- Ran the weekly demo", "- Built the order service\n- Ran the weekly demo"),
        ("Line with trailing spaces   \n   and leading ones", "Line with trailing spaces and leading ones"),
        ("Built event-\ndriven services for many clients", "Built event-driven services for many clients"),
        ("", ""),
    ],
    ids=["wrapped", "one line", "blank line", "short sentence", "bullets", "dashes", "spaces", "hyphen", "empty"],
)  # fmt: skip
def test_line_wraps_are_joined_and_real_breaks_are_kept(text, expected):
    assert importing.unwrap(text) == expected


def test_an_imported_summary_has_no_line_wraps():
    read = FakeAI().read_resume(ResumeSource(text=f"Asha Rao\nSummary\n{WRAPPED}")).value
    [summary] = importing.build_content(read).sections
    assert summary.text == JOINED


# --- skills


SKILLS = """Asha Rao
Skills
Languages: Python, TypeScript, SQL
Backend: FastAPI, Node.js, REST APIs, Event-Driven Architecture,
Kafka, RabbitMQ, Redis
Frontend: React, Microfrontends (Module Federation,
Webpack 5)
Data and AI: Spark, MongoDB; LLM integration (Claude,
GPT, Llama 3), AI Agents
Tools
Git, Docker"""


def test_wrapped_skill_lines_stay_in_their_group():
    read = FakeAI().read_resume(ResumeSource(text=SKILLS)).value
    [skills] = importing.build_content(read).sections
    assert [(g.name, g.skills) for g in skills.groups] == [
        ("Languages", ["Python", "TypeScript", "SQL"]),
        ("Backend", ["FastAPI", "Node.js", "REST APIs", "Event-Driven Architecture", "Kafka", "RabbitMQ", "Redis"]),
        ("Frontend", ["React", "Microfrontends (Module Federation, Webpack 5)"]),
        ("Data and AI", ["Spark", "MongoDB", "LLM integration (Claude, GPT, Llama 3)", "AI Agents"]),
        ("Tools", ["Git", "Docker"]),
    ]


# --- the whole way, from a real PDF


def long_resume() -> ResumeContent:
    def ident(n):
        return f"00000000-0000-4000-8000-{n:012d}"

    return ResumeContent.model_validate({
        "basics": {"full_name": "Asha Rao", "email": "asha@example.com"},
        "sections": [
            {"id": ident(1), "type": "summary", "title": "Summary", "hidden": False, "text": JOINED},
            {"id": ident(2), "type": "skills", "title": "Skills", "hidden": False, "groups": [
                {"id": ident(3), "name": "Backend", "hidden": False, "skills": [
                    "FastAPI", "Node.js", "Express.js", "REST APIs", "gRPC", "WebSockets", "Microservices",
                    "Event-Driven Architecture", "Async Worker Queues", "Kafka", "RabbitMQ", "Redis"]},
                {"id": ident(4), "name": "Cloud", "hidden": False, "skills": [
                    "Azure (AKS, VMs, Monitor, DevOps)", "AWS (ECS)", "Docker", "Kubernetes", "CI/CD",
                    "Zero-Downtime Deployment", "OpenTelemetry", "Grafana", "Prometheus", "Terraform"]},
            ]},
        ],
    })  # fmt: skip


@pytest.mark.skipif(not find_pdflatex(""), reason="LaTeX is not installed")
def test_a_pdf_whose_lines_wrap_is_read_back_whole(client, ctx):
    pdf = render_resume(long_resume(), BUILTIN["classic"], LocalCompiler(find_pdflatex(""))).pdf
    import_id = start(client, data=pdf, name="resume.pdf")
    Worker(ctx).run_all()
    content = get(client, import_id)["content"]
    summary = next(s for s in content["sections"] if s["type"] == "summary")
    skills = next(s for s in content["sections"] if s["type"] == "skills")
    assert summary["text"] == JOINED
    assert [g["name"] for g in skills["groups"]] == ["Backend", "Cloud"]
    assert "Azure (AKS, VMs, Monitor, DevOps)" in skills["groups"][1]["skills"]
    assert skills["groups"][0]["skills"][-3:] == ["Kafka", "RabbitMQ", "Redis"]
