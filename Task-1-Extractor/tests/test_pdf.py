"""Offline Function 1 tests using real, temporary PyMuPDF documents."""
from pathlib import Path
import os

import pymupdf
import pytest

from src.task1 import Document, ExtractionError, validate_and_extract_pdfs
from src.task1.pdf import clean_text


@pytest.fixture
def make_pdf(tmp_path):
    """Generate valid PDF fixtures; no downloads or committed fixture files."""
    def create(name="sample.pdf", pages=("1 Docker security\n1.1 Restrict daemon access.",), **save_options):
        path = tmp_path / name
        with pymupdf.open() as pdf:
            for text in pages:
                page = pdf.new_page()
                if text:
                    page.insert_text((72, 72), text)
            pdf.save(path, **save_options)
        return path
    return create


def test_extracts_every_page_preserving_order_and_structure(make_pdf):
    first = make_pdf("first.pdf", (
        "1 Docker daemon\n1.1 Restrict daemon access.",
        "2 Containers\n2.1 Set --read-only=true.\n2.2 Set USER app.",
    ))
    second = make_pdf("second.pdf", ("3 Logging\n3.1 Enable audit logging.",))

    documents = validate_and_extract_pdfs([str(first), second])

    assert all(isinstance(document, Document) for document in documents)
    assert [document.filename for document in documents] == ["first.pdf", "second.pdf"]
    assert [document.input_position for document in documents] == [1, 2]
    assert documents[0].path == first.resolve()
    assert len(documents[0].pages) == 2
    assert "1 Docker daemon" in documents[0].text
    assert "2.1 Set --read-only=true." in documents[0].pages[1].text
    assert "2.2 Set USER app." in documents[0].text
    assert "3.1 Enable audit logging." in documents[1].text
    for document in documents:
        assert "".join(document.text[p.start:p.end] for p in document.pages) == document.text
        for number, page in enumerate(document.pages, 1):
            assert page.number == number
            assert document.text[page.start:page.end] == f"[Page {number}]\n{page.text}\n\n"


def test_same_pdf_is_two_distinct_input_positions(make_pdf):
    path = make_pdf()
    first, second = validate_and_extract_pdfs((path, path))
    assert first is not second
    assert first.path == second.path
    assert first.text == second.text
    assert (first.input_position, second.input_position) == (1, 2)


@pytest.mark.parametrize("paths", [[], ["one.pdf"], ["a.pdf", "b.pdf", "c.pdf"], "a.pdf", None, 7, iter([])])
def test_requires_exactly_two_paths(paths):
    with pytest.raises(ExtractionError, match="Exactly two PDF paths"):
        validate_and_extract_pdfs(paths)


@pytest.mark.parametrize("invalid", [None, 42, b"file.pdf", "", "bad\x00.pdf"])
def test_invalid_path_values_are_meaningful_errors(make_pdf, invalid):
    with pytest.raises(ExtractionError, match="Input 2.*[Pp]ath"):
        validate_and_extract_pdfs([make_pdf(), invalid])


def test_missing_file_identifies_input_and_path(make_pdf, tmp_path):
    missing = tmp_path / "missing.pdf"
    with pytest.raises(ExtractionError, match=r"Input 2.*missing\.pdf.*missing"):
        validate_and_extract_pdfs([make_pdf(), missing])


def test_directory_is_not_a_pdf(make_pdf, tmp_path):
    directory = tmp_path / "directory.pdf"
    directory.mkdir()
    with pytest.raises(ExtractionError, match="regular file"):
        validate_and_extract_pdfs([make_pdf(), directory])


def test_wrong_extension_rejected_even_with_valid_pdf_contents(make_pdf):
    valid = make_pdf()
    wrong = valid.with_suffix(".txt")
    wrong.write_bytes(valid.read_bytes())
    with pytest.raises(ExtractionError, match=r"\.pdf extension"):
        validate_and_extract_pdfs([valid, wrong])


def test_uppercase_pdf_extension_is_supported(make_pdf):
    path = make_pdf("sample.PDF")
    assert len(validate_and_extract_pdfs([path, path])) == 2


@pytest.mark.parametrize("contents", [b"", b"not a PDF", b"%PDF-1.7\ncorrupt content\n%%EOF"])
def test_empty_or_malformed_pdf_rejected(make_pdf, tmp_path, contents):
    bad = tmp_path / "broken.pdf"
    bad.write_bytes(contents)
    with pytest.raises(ExtractionError, match=r"Input 2.*broken\.pdf"):
        validate_and_extract_pdfs([make_pdf(), bad])


def test_unreadable_permission_bits_rejected(make_pdf, monkeypatch):
    good = make_pdf("good.pdf")
    unreadable = make_pdf("unreadable.pdf")
    original_stat = Path.stat

    def without_read_bits(self, *args, **kwargs):
        result = original_stat(self, *args, **kwargs)
        if self == unreadable:
            values = list(result)
            values[0] &= ~0o444
            return os.stat_result(values)
        return result

    # Windows chmod changes the read-only attribute, not POSIX read bits.
    # Simulate this metadata condition on every platform; the separate open
    # denial test exercises a real PermissionError from the file access layer.
    monkeypatch.setattr(Path, "stat", without_read_bits)
    with pytest.raises(ExtractionError, match="unreadable"):
        validate_and_extract_pdfs([good, unreadable])


def test_open_permission_error_identifies_source(make_pdf, monkeypatch):
    path = make_pdf()
    original_open = Path.open

    def denied_open(self, *args, **kwargs):
        if self == path:
            raise PermissionError("access denied by filesystem")
        return original_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", denied_open)
    with pytest.raises(ExtractionError, match=r"Input 1.*sample\.pdf.*access denied"):
        validate_and_extract_pdfs([path, path])


def test_password_protected_pdf_rejected(make_pdf):
    path = make_pdf(
        "encrypted.pdf", encryption=pymupdf.PDF_ENCRYPT_AES_256,
        owner_pw="fixture-owner", user_pw="fixture-reader",
    )
    with pytest.raises(ExtractionError, match="Encrypted PDF requires a password"):
        validate_and_extract_pdfs([path, path])


def test_blank_document_requires_ocr(make_pdf):
    path = make_pdf(pages=("", ""))
    with pytest.raises(ExtractionError, match="No extractable text.*OCR"):
        validate_and_extract_pdfs([path, path])


def test_image_only_document_requires_ocr(tmp_path):
    path = tmp_path / "scan.pdf"
    # A real image embedded in the PDF, with no hidden text layer.
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, (0, 0, 10, 10), False)
    pixmap.clear_with(255)
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_image(pymupdf.Rect(72, 72, 172, 172), pixmap=pixmap)
        pdf.save(path)
    with pytest.raises(ExtractionError, match="No extractable text"):
        validate_and_extract_pdfs([path, path])


def test_blank_pages_are_retained_and_warned(make_pdf, caplog):
    path = make_pdf(pages=("1.1 Restrict access.", "", "2.1 Enable logging."))
    document = validate_and_extract_pdfs([path, path])[0]
    assert len(document.pages) == 3
    assert document.pages[1].text == ""
    assert "[Page 2]" in document.text
    assert "page 2 has no extractable text" in caplog.text


def test_clean_text_preserves_technical_content():
    assert clean_text("  1.1  Set --user=app\n\n\n  /etc/docker/daemon.json\x00 ") == (
        "1.1 Set --user=app\n\n/etc/docker/daemon.json"
    )


def test_checklist_boxes_removed_without_losing_settings():
    from src.task1.pdf import clean_text
    text = '3.1 Ensure /etc/docker permissions are \uf06f \uf06f\n644 or more restrictive; --flag=false.'
    cleaned = clean_text(text)
    assert '\uf06f' not in cleaned
    assert '/etc/docker' in cleaned and '644' in cleaned and '--flag=false' in cleaned
