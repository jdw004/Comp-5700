# Task 1 — Function 1: PDF validation and extraction

This component reads exactly two PDF files and returns their text and page
information. It does not load a language model or create KDE/YAML output.
The original assignment remains in `docs/ASSIGNMENT.md`.

## Setup

Use Python 3.10 or newer. The only dependencies for this component are
PyMuPDF (PDF parsing) and pytest (tests). Install them inside the project:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Usage

Run from `Task-1-Extractor/`:

```python
from src.task1 import ExtractionError, validate_and_extract_pdfs

try:
    documents = validate_and_extract_pdfs([
        "docker-cis-v0.pdf",
        "docker-cis-v1.pdf",
    ])
except ExtractionError as error:
    print(error)
else:
    for document in documents:
        print(document.input_position, document.filename, len(document.pages))
        print(document.pages[0].text)
```

Any two paths can be used; filenames and benchmark versions are not hardcoded.
The same file can be supplied twice and produces separate input positions.
Relative paths are resolved against the working directory. Paths can be strings
or `pathlib.Path` instances, passed in a list or tuple.

Each immutable `Document` contains:

- `filename`: source basename.
- `path`: absolute source path.
- `input_position`: 1 or 2, independent of filename.
- `text`: all extracted pages in order, with `[Page N]` markers.
- `pages`: ordered tuple of `Page` objects containing the one-based `number`,
  extracted `text`, and `start`/`end` character offsets into the document text.
  Offsets include the page marker and trailing separators, so concatenating
  `document.text[page.start:page.end]` reproduces the complete document text.

## Validation and limitations

The function checks the argument count, path types, `.pdf` extension
(case-insensitive), existence, regular-file status, readability, nonempty data,
PDF header, and parser integrity. PDFs requiring parser repair are conservatively
rejected, even if PyMuPDF could recover some content. Parser errors and filesystem
errors identify the input position and path. Password-protected PDFs require an
unlocked copy; password handling is outside this component.

Text is extracted from every page in reading order using PyMuPDF. Headings,
numbered recommendations, line breaks, command-line flags and punctuation are
retained when present in the PDF text layer. Horizontal whitespace is collapsed,
null characters are removed, and excess blank lines are reduced. No heading
recognition, requirement interpretation, OCR, or dehyphenation is attempted.
Complex columns and unusual font encodings may still affect reading order or
text fidelity.

A PDF with no extractable text is rejected with an OCR explanation. Empty or
image-only pages in an otherwise textual PDF remain in the page list and emit
warnings through Python's standard logging module; image contents are not
extracted. PDF parsing is an integrity check, not a malware certification.

## Tests

```bash
python -m pytest -q
```

Tests generate temporary PDFs using PyMuPDF, including multiple pages, encrypted
files, and an image-only page. They also cover invalid counts and path types,
missing files, directories, incorrect extensions, empty/corrupt inputs,
permission failures, same-file input, page offsets and technical text retention.
Once dependencies are installed, tests need no network access or model download.

## Files and scope

- `src/task1/pdf.py`: `validate_and_extract_pdfs` and text cleanup.
- `src/task1/schemas.py`: `Document`, `Page`, and `ExtractionError`.
- `src/task1/__init__.py`: public imports for this component.
- `tests/test_pdf.py`: temporary-fixture tests.
- `outputs/`: reserved output directory; Function 1 returns data in memory.

The prompt generators are documented in the root README and PROMPT.md. They are
independent of PDF extraction. Earlier inference-related data scaffolding remains
unused; Gemma integration is a later component.
