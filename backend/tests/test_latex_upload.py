"""Reading resumes written in LaTeX, including Overleaf zips. The LaTeX is read as text, never run."""

import io
import zipfile

import pytest

from app.documents.latex_reader import read_tex, read_zip
from app.documents.upload import check_upload
from app.errors import ApiError
from app.tasks.worker import Worker
from tests.test_imports import confirm, get, start

TEX = r"""
\documentclass[letterpaper,11pt]{article}
\usepackage{titlesec}
% a comment with Secret Company
\newcommand{\resumeItem}[1]{\item\small{#1}}
\begin{document}
\begin{center}
  \textbf{\Huge \scshape Asha Rao} \\ \vspace{1pt}
  \small +91 98765 43210 $|$ \href{mailto:asha@example.com}{\underline{asha@example.com}}
\end{center}
\section{Experience}
  \resumeSubheading{Software Engineer}{Jul 2023 -- Present}{Brightpath Systems}{Pune}
    \resumeItemListStart
      \resumeItem{Built the order service in \textbf{FastAPI}, handling 100\% of R\&D traffic}
      \resumeItem{Worked on database performance}
    \resumeItemListEnd
\section{Skills}
  \textbf{Languages}{: Python, SQL}
\end{document}
"""


def zipped(files: dict[str, str]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in files.items():
            archive.writestr(name, text)
    return out.getvalue()


def test_text_is_kept_and_commands_are_not():
    text = read_tex(TEX).plain
    for expected in (
        "Asha Rao", "asha@example.com", "Software Engineer", "Jul 2023 – Present", "Brightpath Systems",
        "Built the order service in FastAPI, handling 100% of R&D traffic", "Languages: Python, SQL",
    ):  # fmt: skip
        assert expected in text, text
    for unwanted in ("documentclass", "titlesec", "vspace", "Secret Company", "mailto", "1pt", "\\", "{"):
        assert unwanted not in text, text


def test_the_source_without_the_preamble_is_kept_for_the_ai():
    source = read_tex(TEX).source
    assert r"\resumeItem{Worked on database performance}" in source
    assert "Secret Company" not in source and "titlesec" not in source


def test_a_file_without_a_document_is_read_as_it_is():
    assert "Worked hard" in read_tex(r"\item Worked hard").plain


def test_an_overleaf_zip_is_read_with_its_parts():
    data = zipped({
        "README.md": "x",
        "main.tex": r"\documentclass{article}\begin{document}Asha Rao \input{sections/work}\include{skills.tex}\end{document}",
        "sections/work.tex": "Software Engineer at Brightpath",
        "skills.tex": "Python",
    })  # fmt: skip
    text = read_zip(data).plain
    assert "Asha Rao" in text and "Brightpath" in text and "Python" in text


def test_parts_cannot_be_read_from_outside_the_zip():
    data = zipped(
        {"main.tex": r"\documentclass{article}\begin{document}A\input{../../secret}\input{/etc/passwd}\end{document}"}
    )
    assert read_zip(data).plain.strip() == "A"


def test_parts_that_include_each_other_end():
    data = zipped(
        {
            "main.tex": r"\documentclass{article}\begin{document}A\input{b}\end{document}",
            "b.tex": r"B\input{main}\input{b}",
        }
    )
    assert "B" in read_zip(data).plain


@pytest.mark.parametrize(
    ("name", "data", "code"),
    [
        ("cv.zip", zipped({"notes.txt": "hello"}), "unsupported_file"),
        ("cv.zip", b"PK\x03\x04 broken", "file_unreadable"),
        ("cv.zip", zipped({"main.tex": "\\documentclass{article}", "big.bin": "0" * (120 * 1024 * 1024)}), "file_unreadable"),
        ("cv.tex", b"\xff\xfe\x00\x01binary\x00", "unsupported_file"),
        ("cv.tex", b"   ", "file_unreadable"),
        ("cv.tex", b"x" * (1024 * 1024 + 1), "file_unreadable"),
    ],
    ids=["no tex", "broken", "bomb", "binary", "blank", "huge"],
)  # fmt: skip
def test_bad_uploads_are_refused(name, data, code):
    with pytest.raises(ApiError) as caught:
        check_upload(name, data)
    assert caught.value.code == code


@pytest.mark.parametrize(("name", "data"), [("cv.tex", TEX.encode()), ("cv.zip", zipped({"main.tex": TEX}))])
def test_a_latex_upload_becomes_fields_and_needs_a_template(client, ctx, name, data):
    worker = Worker(ctx)
    item = get(client, start(client, data=data, name=name))
    worker.run_all()
    item = get(client, item["id"])
    assert (item["status"], item["source"]["kind"]) == ("needs_review", name[-3:])
    assert "asha@example.com" in str(item["content"])
    assert item["keep_look"]["available"] is False and "LaTeX" in item["keep_look"]["reason"]
    template_id = client.get("/templates").json()["items"][0]["id"]
    assert confirm(client, item, render_mode="template", template_id=template_id).status_code == 201


def test_old_encodings_are_read():
    assert "José" in read_tex("José".encode("latin-1")).plain
