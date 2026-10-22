"""Validated YAML publication and append-only, verbatim invocation TEXT logs."""
from collections.abc import Iterable, Sequence
import errno
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
import unicodedata

import yaml

from .parsing import validate_response_schema
from .prompts import BUILDERS
from .schemas import MODEL_ID, Document, Element, ExtractionError, ExtractionRecord, elements_to_dict


class OutputError(ExtractionError):
    """Output validation or writing failed; the run must not report success."""


def yaml_output_paths(documents: Sequence[Document], output_dir: str | Path) -> list[Path]:
    """Plan exactly two paths, distinguishing equal stems even across directories."""
    if len(documents) != 2 or not all(isinstance(document, Document) for document in documents):
        raise OutputError("YAML output requires exactly two Document objects.")
    directory = Path(output_dir).expanduser().resolve()
    stems = [Path(document.filename).stem for document in documents]
    keys = [unicodedata.normalize("NFC", stem).casefold() for stem in stems]
    if keys[0] == keys[1]:
        stems = [f"{stem}-input{position}" for position, stem in enumerate(stems, 1)]
    # basename prevents a malformed manually-created Document from escaping the directory.
    return [directory / f"{Path(stem).name}-kdes.yaml" for stem in stems]


def ensure_yaml_destinations_available(paths: Sequence[Path]) -> None:
    """Do not overwrite results from an earlier execution or other user files."""
    for path in paths:
        try:
            if os.name == "nt" and len(path.name.encode("utf-16-le")) // 2 > 255:
                raise OSError(errno.ENAMETOOLONG, "Filename exceeds the Windows component limit")
            # exists() treats some Windows errors (including overlong names) as
            # missing files. lstat() also detects dangling symlinks and retains
            # meaningful filesystem errors before model loading.
            try:
                path.lstat()
                exists = True
            except FileNotFoundError as exc:
                if getattr(exc, "winerror", None) not in (None, 2, 3):
                    raise
                exists = False
        except OSError as exc:
            raise OutputError(f"Cannot inspect output destination {path.name[:120]!r}: {exc.strerror}") from exc
        if exists:
            raise OutputError(f"Output already exists: {path}. Choose a new output directory.")


def validate_yaml_schema(value: Any) -> None:
    """Enforce a nonempty element1..elementN mapping with no unrelated metadata."""
    if not isinstance(value, dict) or not value:
        raise OutputError("YAML must be a nonempty elementN mapping.")
    expected = [f"element{number}" for number in range(1, len(value) + 1)]
    if list(value) != expected:
        raise OutputError("YAML keys must be consecutive element1, element2, ... in order.")
    try:
        validate_response_schema({"elements": list(value.values())})
    except ExtractionError as exc:
        raise OutputError(f"Invalid YAML entry: {exc}") from exc


def write_kde_yaml_files(
    documents: Sequence[Document],
    elements_by_document: Sequence[Sequence[Element]],
    output_dir: str | Path,
) -> list[Path]:
    """Write exactly two consolidated outputs and reload/validate each one.

    Both payloads are validated and staged before publication. Exclusive hard-link
    creation prevents overwriting existing files, including concurrent writers.
    On a normal write failure, any files published by this call are removed.
    An abrupt process/OS termination can still leave a partial pair.
    """
    paths = yaml_output_paths(documents, output_dir)
    if len(elements_by_document) != 2:
        raise OutputError("Exactly two consolidated KDE collections are required.")
    ensure_yaml_destinations_available(paths)
    payloads = []
    for document, elements in zip(documents, elements_by_document):
        if not elements:
            raise OutputError(f"{document.filename}: no valid source-supported KDEs; no YAML was written.")
        try:
            payload = elements_to_dict(elements)
        except ExtractionError as exc:
            raise OutputError(f"{document.filename}: invalid consolidated Element.") from exc
        validate_yaml_schema(payload)
        payloads.append(payload)

    published: list[Path] = []
    try:
        paths[0].parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix=".task1-", dir=paths[0].parent) as staging:
            staged = []
            for number, payload in enumerate(payloads, 1):
                temporary = Path(staging) / f"input{number}.yaml"
                temporary.write_text(yaml.safe_dump(
                    payload, sort_keys=False, allow_unicode=True,
                    default_flow_style=False, width=100,
                ), encoding="utf-8")
                _verify_yaml_file(temporary, payload)
                staged.append(temporary)
            for temporary, target, payload in zip(staged, paths, payloads):
                os.link(temporary, target)
                published.append(target)
                _verify_yaml_file(target, payload)
    except (OSError, yaml.YAMLError, OutputError) as exc:
        cleanup_failures = []
        for path in published:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                cleanup_failures.append(str(path))
        detail = f"Could not publish the YAML pair: {exc}"
        if cleanup_failures:
            detail += f"; incomplete cleanup, inspect: {', '.join(cleanup_failures)}"
        raise OutputError(detail) from exc
    return paths


def _verify_yaml_file(path: Path, expected: dict[str, Any]) -> None:
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    validate_yaml_schema(loaded)
    if loaded != expected:
        raise OutputError(f"YAML round-trip changed the extracted data in {path}.")


def _format_record(record: ExtractionRecord) -> str:
    """Use literal assignment labels on separate lines, without colons or markup.

    Required labels: LLM Name, Prompt Used, Prompt Type, and LLM Output.
    """
    if not isinstance(record, ExtractionRecord) or record.model_id != MODEL_ID:
        raise OutputError(f"Log records must identify the actual {MODEL_ID} checkpoint.")
    if record.prompt_type not in BUILDERS:
        raise OutputError(f"Unknown prompt type in invocation log: {record.prompt_type!r}")
    if not isinstance(record.prompt, str) or (record.response is not None and not isinstance(record.response, str)):
        raise OutputError("Invocation prompts and returned responses must be strings.")
    return (
        "=" * 72 + "\n"
        f"LLM Name\n{record.model_id}\n\n"
        f"Prompt Used\n{record.prompt}\n\n"
        f"Prompt Type\n{record.prompt_type}\n\n"
        f"LLM Output\n{record.response if record.response is not None else ''}\n\n"
        f"Source PDF\n{record.source_filename}\n\n"
        f"Input Position\n{record.input_position}\n\n"
        f"Chunk\n{record.chunk_number}/{record.total_chunks}\n\n"
        + (f"Subchunk\n{record.subchunk}\n\n"
           f"Source Character Offsets\n{record.source_start}:{record.source_end}\n\n"
           if record.subchunk else "") +
        f"Pages\n{', '.join(map(str, record.pages))}\n\n"
        f"Attempt\n{record.attempt}\n\n"
        f"Retry\n{'yes' if record.attempt > 1 else 'no'}\n\n"
        f"Parsing Status\n{record.status}\n\n"
        f"Response Returned\n{'yes' if record.response is not None else 'no'}\n\n"
        f"Timestamp\n{record.timestamp}\n\n"
        f"Finish Reason\n{record.finish_reason or ''}\n\n"
        f"Input Tokens\n{record.input_tokens if record.input_tokens is not None else ''}\n\n"
        f"Output Tokens\n{record.output_tokens if record.output_tokens is not None else ''}\n\n"
        f"Recoveries\n{', '.join(record.recoveries)}\n\n"
        f"Validation/Generation Error\n{record.error or ''}\n\n"
        f"Rendered Chat Prompt\n{record.rendered_prompt}\n\n"
    )


def write_llm_outputs_log(extraction_records: Iterable[ExtractionRecord], output_path: str | Path) -> Path:
    """Append all supplied invocation records to a UTF-8 TEXT file and flush it.

    Pass each batch once; existing records are never truncated or deduplicated.
    Prompts and responses are written verbatim, including line endings. An empty
    batch creates an empty log (or preserves an existing one), not a fake record.
    """
    path = Path(output_path).expanduser().resolve()
    records = [_format_record(record) for record in extraction_records]
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8", newline="") as stream:
            for record in records:
                stream.write(record)
            stream.flush()
            os.fsync(stream.fileno())
    except OSError as exc:
        raise OutputError(f"Could not write LLM output log {path}: {exc}") from exc
    return path
