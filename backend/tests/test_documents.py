"""Reading uploaded files, and refusing unsafe ones."""

import io
import zipfile

import pypdfium2 as pdfium
import pytest

from app.documents.docx_reader import read_docx
from app.documents.upload import check_upload
from app.errors import ApiError
from tests import docx_samples as samples


def blank_pdf() -> bytes:
    document = pdfium.PdfDocument.new()
    document.new_page(200, 200)
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


def texts(data):
    return [p.text for p in read_docx(data)]


# --- reading Word files


def test_headers_body_and_tables_are_all_read():
    found = "\n".join(texts(samples.resume_docx()))
    for expected in (
        "asha@example.com",
        "Asha Rao",
        "Worked on database performance",
        "Python, SQL",
        "Docker",
    ):
        assert expected in found


def test_contact_details_in_the_header_come_first():
    assert texts(samples.resume_docx())[0] == "asha@example.com | +91 98765 43210 | Pune, India"


def test_text_boxes_are_read_once():
    assert texts(samples.docx_with_text_box()) == ["Before the box", "Certified in Box Work", "After the box"]


def test_tracked_deletions_are_left_out_and_insertions_kept():
    assert texts(samples.docx_with_deleted_text()) == ["Kept added"]


def test_bold_inside_a_line_and_links_become_marks():
    marked = [p.marked for p in read_docx(samples.resume_docx())]
    assert "Built the order service in **FastAPI**, handling 2M requests a day" in marked
    assert "Find me on [GitHub](https://github.com/example)" in marked


def test_a_line_that_is_all_bold_is_not_marked():
    assert "Asha Rao" in [p.marked for p in read_docx(samples.resume_docx())]


def test_bullets_are_recognised():
    bullets = [p.text for p in read_docx(samples.resume_docx()) if p.is_bullet]
    assert bullets == [
        "Built the order service in FastAPI, handling 2M requests a day",
        "Worked on database performance",
        "Organised the team's weekly demo",
    ]


def test_every_paragraph_has_its_own_place():
    places = [p.place for p in read_docx(samples.resume_docx())]
    assert len(places) == len(set(places))


# --- accepting and refusing uploads


@pytest.mark.parametrize(
    ("name", "data", "kind"),
    [("cv.docx", samples.resume_docx(), "docx"), ("CV.PDF", blank_pdf(), "pdf")],
)
def test_normal_files_are_accepted(name, data, kind):
    assert check_upload(name, data) == kind


@pytest.mark.parametrize(
    ("name", "data", "code"),
    [
        ("cv.exe", b"MZ", "unsupported_file"),
        ("cv", b"%PDF-1.7", "unsupported_file"),
        ("cv.docm", samples.resume_docx(), "unsupported_file"),
        ("cv.docx", samples.docx_with_macros(), "unsupported_file"),
        ("cv.docx", samples.docx_with_outside_template(), "unsupported_file"),
        ("cv.pdf", samples.resume_docx(), "unsupported_file"),
        ("cv.docx", blank_pdf(), "unsupported_file"),
        ("cv.docx", samples.zip_bomb(), "file_unreadable"),
        ("cv.docx", b"PK\x03\x04 broken", "file_unreadable"),
        ("cv.pdf", b"%PDF-1.7 broken", "file_unreadable"),
        ("cv.pdf", b"", "file_unreadable"),
    ],
    ids=lambda v: v if isinstance(v, str) else "",
)
def test_unsafe_or_broken_files_are_refused(name, data, code):
    with pytest.raises(ApiError) as caught:
        check_upload(name, data)
    assert caught.value.code == code


def test_the_contents_of_a_doc_file_are_never_used_as_a_file_name(tmp_path):
    """The library we use opens short byte strings as paths."""
    target = tmp_path / "private.doc"
    target.write_bytes(bytes.fromhex("d0cf11e0a1b11ae1") + b"0" * 2000)
    with pytest.raises(ApiError) as caught:
        check_upload("cv.doc", str(target).encode())
    assert caught.value.code == "unsupported_file"
    assert caught.value.message == "This is not a Word .doc file."


def test_a_password_protected_pdf_is_refused():
    with pytest.raises(ApiError) as caught:
        check_upload("cv.pdf", ENCRYPTED_PDF)
    assert caught.value.code == "file_unreadable"


def test_a_zip_that_is_not_a_word_file_is_refused():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("hello.txt", "hi")
    with pytest.raises(ApiError) as caught:
        check_upload("cv.docx", out.getvalue())
    assert caught.value.code == "unsupported_file"


# A one-page PDF locked with the RC4 40-bit handler. The user password is not empty.
ENCRYPTED_PDF = (
    b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
    b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
    b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 100 100]>>endobj\n"
    b"4 0 obj<</Filter/Standard/V 1/R 2/Length 40/P -44"
    b"/O<2055c756c72e1ad702608e8196acad447ad32d17cff583235f6dd15fed7dab67>"
    b"/U<6b2d3f1e8c9a7b5d4c3e2f1a0b9c8d7e6f5a4b3c2d1e0f9a8b7c6d5e4f3a2b1c>>>endobj\n"
    b"trailer<</Root 1 0 R/Encrypt 4 0 R/ID[<00112233445566778899aabbccddeeff>"
    b"<00112233445566778899aabbccddeeff>]/Size 5>>\n%%EOF"
)
