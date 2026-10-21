"""Validate both PDF inputs and retain every page's extractable text."""
import logging
import re
from collections.abc import Sequence
from pathlib import Path

import pymupdf

from .schemas import Document, ExtractionError, Page

LOGGER = logging.getLogger(__name__)


def clean_text(text: str) -> str:
    """Normalize horizontal whitespace, preserving lines, commands and punctuation."""
    # Empty checklist boxes (including the common Wingdings PDF glyph) are
    # layout artifacts, not part of the requirement or a configuration value.
    text = text.translate(str.maketrans({"\uf06f": " ", "\u2610": " ", "\u25a1": " "}))
    lines = [re.sub(r"[^\S\n]+", " ", line).strip() for line in text.replace("\x00", "").splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def validate_and_extract_pdfs(pdf_paths: Sequence[str | Path]) -> list[Document]:
    """Validate and extract exactly two PDFs, preserving their input order.

    Paths may be strings or Path objects. The same file can occupy both input
    positions. Returned page offsets delimit page blocks in Document.text,
    including the generated page marker and trailing blank line.

    Raises ExtractionError for invalid arguments, unreadable/malformed PDFs,
    password-protected PDFs, or documents with no extractable text. Image-only
    pages in an otherwise textual document are retained and logged as warnings.
    No OCR, model inference, or output-file writing is performed.
    """
    if (
        isinstance(pdf_paths, (str, bytes, Path))
        or not isinstance(pdf_paths, Sequence)
        or len(pdf_paths) != 2
    ):
        raise ExtractionError("Exactly two PDF paths are required (the same PDF is allowed twice).")
    documents: list[Document] = []
    for position, value in enumerate(pdf_paths, 1):
        label = f"Input {position} ({value!r})"
        try:
            if not isinstance(value, (str, Path)):
                raise ExtractionError("Expected a file path as a string or pathlib.Path.")
            if isinstance(value, str) and (not value.strip() or "\x00" in value):
                raise ExtractionError("File path is empty or contains a null character.")
            path = Path(value).expanduser()
            label = f"Input {position} ({path})"
            if path.suffix.lower() != ".pdf":
                raise ExtractionError("Expected a .pdf extension.")
            if not path.is_file():
                raise ExtractionError("Path is missing or is not a regular file.")
            # Check permission bits as well as actually opening (including privileged users).
            if path.stat().st_mode & 0o444 == 0:
                raise ExtractionError("File is unreadable: no read permission bits.")
            with path.open("rb") as stream:
                header = stream.read(1024)
            if not header:
                raise ExtractionError("File is empty.")
            if b"%PDF-" not in header:
                raise ExtractionError("File does not contain a PDF header.")
            pages: list[Page] = []
            parts: list[str] = []
            offset = 0
            with pymupdf.open(path) as pdf:
                if not pdf.is_pdf or pdf.is_repaired:
                    raise ExtractionError("Malformed PDF (parser repair was required).")
                if pdf.needs_pass:
                    raise ExtractionError("Encrypted PDF requires a password; provide an unlocked copy.")
                for number, page in enumerate(pdf, 1):
                    text = clean_text(page.get_text("text", sort=True))
                    if not text:
                        LOGGER.warning("%s: page %d has no extractable text; image content needs OCR.", label, number)
                    part = f"[Page {number}]\n{text}\n\n"
                    pages.append(Page(number, text, offset, offset + len(part)))
                    parts.append(part)
                    offset += len(part)
            if not any(page.text for page in pages):
                raise ExtractionError("No extractable text; scanned/image-only PDFs require OCR first.")
            documents.append(Document(path.name, path.resolve(), "".join(parts), tuple(pages), position))
        except (OSError, RuntimeError, ValueError) as exc:
            raise ExtractionError(f"{label}: {exc}") from exc
    return documents
