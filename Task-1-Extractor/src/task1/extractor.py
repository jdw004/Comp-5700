"""Execute all strategies, consolidate KDEs, and publish YAML plus invocation logs."""
from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime, timezone
import logging
from pathlib import Path

from .chunking import chunk_document
from .checkpoint import Checkpoint, run_fingerprint
from .consolidation import consolidate_kdes
from .model import GemmaModel, ModelConfig, ModelError, positive_integer
from .outputs import (
    OutputError, ensure_yaml_destinations_available, write_kde_yaml_files,
    write_llm_outputs_log, yaml_output_paths,
)
from .parsing import ResponseValidationError, parse_model_response
from .prompts import BUILDERS, RETRY_SUFFIX
from .schemas import (
    MODEL_ID, Chunk, ChunkExtraction, Document, DocumentExtraction, ExtractionError,
    ExtractionRecord, ExtractionResult,
)

LOGGER = logging.getLogger(__name__)


class ExtractionRunError(ExtractionError):
    """A failed run retaining all completed responses and validation diagnostics."""

    def __init__(self, message: str, partial_result: ExtractionResult) -> None:
        super().__init__(message)
        self.partial_result = partial_result

    @property
    def records(self) -> list[ExtractionRecord]:
        return self.partial_result.records


class ChunkResponseError(ExtractionRunError):
    """Only invalid generated responses qualify for smaller-chunk recovery."""


def _validate_documents(documents: Sequence[Document]) -> list[Document]:
    if isinstance(documents, (str, bytes)) or not isinstance(documents, Sequence) or len(documents) != 2:
        raise ExtractionError("Exactly two validated Document objects are required.")
    validated = []
    for position, document in enumerate(documents, 1):
        if not isinstance(document, Document):
            raise ExtractionError(f"Input {position} must be a validated Document object, not a file path.")
        if not isinstance(document.filename, str) or not document.filename.strip():
            raise ExtractionError(f"Input {position} has no valid source filename.")
        if not isinstance(document.text, str) or not document.text.strip():
            raise ExtractionError(f"Input {position} ({document.filename}) has no extractable text.")
        # Identity is positional, even if a caller supplies the same object twice
        # or reverses an earlier validation result. Do not mutate the caller's data.
        validated.append(
            document if document.input_position == position
            else replace(document, input_position=position)
        )
    return validated


def _extract_chunk(
    model: GemmaModel,
    document: DocumentExtraction,
    chunk: Chunk,
    chunk_number: int,
    strategy: str,
    run: ExtractionResult,
    checkpoint: Checkpoint,
    *,
    subchunk: str = "",
) -> ChunkExtraction:
    base_prompt = BUILDERS[strategy](document.document.filename, chunk.text)
    location = (
        f"Input {document.document.input_position}/2 ({document.document.filename}), "
        f"{strategy}, chunk {chunk_number}/{len(document.chunks)}"
        + (f", subchunk {subchunk}" if subchunk else "")
    )
    for attempt in (1, 2):
        prompt = base_prompt if attempt == 1 else base_prompt + RETRY_SUFFIX
        LOGGER.info("%s, attempt %d/2", location, attempt)
        record = ExtractionRecord(
            source_filename=document.document.filename,
            input_position=document.document.input_position,
            chunk_number=chunk_number, total_chunks=len(document.chunks),
            attempt=attempt, prompt_type=strategy, prompt=prompt, response=None,
            status="pending", timestamp=datetime.now(timezone.utc).isoformat(),
            pages=chunk.pages,
            subchunk=subchunk,
            source_start=chunk.start if subchunk else None,
            source_end=chunk.end if subchunk else None,
        )
        record_index = len(run.records)
        run.records.append(record)
        try:
            try:
                generation = model.generate(prompt)
            except KeyboardInterrupt:
                record.status = "interrupted"
                record.error = "Generation interrupted before a response was returned."
                raise
            except ModelError as exc:
                record.status = "generation-error"
                record.error = str(exc)
                raise ExtractionRunError(f"{location}: {exc}", run) from exc
            record.response = generation.text
            record.rendered_prompt = generation.rendered_prompt
            record.input_tokens = generation.input_tokens
            record.output_tokens = generation.output_tokens
            record.finish_reason = generation.finish_reason
            try:
                if generation.finish_reason in {"length", "repetition"}:
                    raise ResponseValidationError(
                        f"Generation stopped for {'a token limit' if generation.finish_reason == 'length' else 'a repeated token loop'}; completeness cannot be established. "
                        "Reduce chunk_size_tokens or max_recommendations; review the raw log."
                    )
                parsed = parse_model_response(generation.text)
            except ResponseValidationError as exc:
                record.status = "invalid"
                record.error = str(exc)
                LOGGER.warning("%s, attempt %d/2: %s", location, attempt, exc)
                if attempt == 2:
                    raise ChunkResponseError(
                        f"{location}: response remained invalid after 2 attempts (one retry): {exc}", run,
                    ) from exc
            else:
                record.status = "valid-recovered" if parsed.recoveries else "valid"
                record.recoveries = parsed.recoveries
                return ChunkExtraction(strategy, chunk_number, chunk, parsed.elements, record_index)
        finally:
            # Persist each attempt before continuing, returning, or raising. Raw
            # failed outputs survive even when a later invocation aborts the run.
            assert run.log_path is not None
            try:
                write_llm_outputs_log([record], run.log_path)
                checkpoint.append(record)
            except OutputError as exc:
                raise ExtractionRunError(f"{location}: {exc}", run) from exc
    raise AssertionError("The bounded attempt loop must return or raise.")


def _smaller_chunks(model: GemmaModel, document: Document, chunk: Chunk) -> list[Chunk]:
    """Repartition exactly this source slice, preserving global offsets and pages."""
    size = len(model.tokenizer.encode(chunk.text, add_special_tokens=False))
    # Small multi-directive chunks can also loop; permit bounded subdivision
    # down to 128 tokens while retaining the existing depth and retry limits.
    if size <= 128:
        return []
    pages = tuple(replace(page, start=max(page.start, chunk.start) - chunk.start,
                          end=min(page.end, chunk.end) - chunk.start,
                          text=document.text[max(page.start, chunk.start):min(page.end, chunk.end)])
                  for page in document.pages if page.start < chunk.end and page.end > chunk.start)
    source = replace(document, text=chunk.text, pages=pages)
    pieces = chunk_document(
        source, model.tokenizer, context_window=model.context_window,
        max_input_tokens=model.config.max_input_tokens, max_new_tokens=model.config.max_new_tokens,
        chunk_size_tokens=min(900, size // 2), overlap_tokens=32,
        max_recommendations=2, prompt_suffix=RETRY_SUFFIX,
    )
    if len(pieces) < 2:
        return []
    return [replace(piece, start=chunk.start + piece.start, end=chunk.start + piece.end)
            for piece in pieces]


def _extract_with_fallback(
    model: GemmaModel, document: DocumentExtraction, chunk: Chunk,
    number: int, strategy: str, run: ExtractionResult, checkpoint: Checkpoint,
    subchunk: str = "", depth: int = 0,
) -> list[ChunkExtraction]:
    """Reuse verified calls or split a persistently invalid chunk, without omissions.

    Splits are deterministic and recomputed on resume. A successful child never
    stands in for its parent: every sibling must succeed before this returns.
    Model setup, memory, logging and checkpoint failures are never split/retried.
    """
    key = (document.document.input_position, strategy, number)
    index = (checkpoint.part_successes.get((*key, subchunk)) if subchunk
             else checkpoint.successes.get(key))
    failed = checkpoint.invalid_retries.get((*key, subchunk))
    saved = index if index is not None else failed
    if saved is not None:
        record = run.records[saved]
        expected = BUILDERS[strategy](document.document.filename, chunk.text)
        if record.attempt == 2:
            expected += RETRY_SUFFIX
        if (record.prompt != expected or record.attempt not in (1, 2)
                or record.total_chunks != len(document.chunks) or record.subchunk != subchunk
                or (subchunk and (record.source_start, record.source_end) != (chunk.start, chunk.end))):
            raise ExtractionRunError("Invalid checkpoint response: cached invocation does not match the planned chunk.", run)
    if index is not None:
        record = run.records[index]
        try:
            if record.finish_reason in {"length", "repetition"}:
                raise ResponseValidationError("Cached response is incomplete.")
            parsed = parse_model_response(record.response)
        except (ResponseValidationError, TypeError) as exc:
            raise ExtractionRunError(f"Invalid checkpoint response: {exc}", run) from exc
        LOGGER.info("Input %d/2 (%s), %s, chunk %d/%d%s: reusing completed invocation",
                    key[0], document.document.filename, strategy, number, len(document.chunks),
                    f", subchunk {subchunk}" if subchunk else "")
        return [ChunkExtraction(strategy, number, chunk, parsed.elements, index)]
    error = None
    if failed is None:
        try:
            return [_extract_chunk(model, document, chunk, number, strategy, run, checkpoint,
                                   subchunk=subchunk)]
        except ChunkResponseError as exc:
            error = exc
    else:
        error = ChunkResponseError(
            f"Input {key[0]}, {strategy}, chunk {number}: saved response remained invalid after 2 attempts.", run)
    pieces = _smaller_chunks(model, document.document, chunk) if depth < 4 else []
    if not pieces:
        raise error
    LOGGER.warning("Input %d/2 (%s), %s, chunk %d/%d%s: splitting failed source into %d smaller pieces",
                   key[0], document.document.filename, strategy, number, len(document.chunks),
                   f", subchunk {subchunk}" if subchunk else "", len(pieces))
    results = []
    for part, piece in enumerate(pieces, 1):
        path = f"{subchunk}.{part}" if subchunk else str(part)
        results.extend(_extract_with_fallback(model, document, piece, number, strategy,
                                              run, checkpoint, path, depth + 1))
    return results


def extract_kdes_with_gemma(
    documents: Sequence[Document],
    *,
    model: GemmaModel | None = None,
    model_config: ModelConfig | None = None,
    chunk_size_tokens: int = 900,
    overlap_tokens: int = 64,
    output_dir: str | Path = "outputs",
    max_recommendations: int = 4,
    resume: bool = False,
) -> ExtractionResult:
    """Return nested input1/input2 -> elementN -> name/requirements dictionaries.

    The result is a dict subclass retaining records, documents and output paths
    as attributes. result.to_dict() returns a plain dict; result['input1'] is
    exactly the first YAML's payload. Input-position keys prevent name collisions.
    Both YAML files and the full TEXT log are written before returning success.

    The default path creates one real GemmaModel, loads it once, and reuses it.
    An existing wrapper may be supplied for reuse (or mocked generation in unit
    tests). Supply model OR model_config, not both. Documents are not reopened.

    Execution order is document, strategy, then chunk. Each invalid response gets
    exactly one new model attempt with a corrective suffix budgeted in advance.
    After two invalid responses, a large chunk is split into smaller source slices
    (up to four levels). Every resulting piece must succeed. Small or persistent
    failures raise ExtractionRunError, whose partial_result retains
    every invocation record and every completed chunk extraction. Setup failures
    have no fabricated invocation records. Raw per-chunk results remain available
    alongside consolidated elements and output paths. Existing YAML targets are
    refused before inference; choose a new output directory for another run.
    resume=True reuses completed calls only when inputs, prompts, settings and
    chunk plans match the checkpoint and its corresponding TEXT log.
    """
    sources = _validate_documents(documents)
    positive_integer(chunk_size_tokens, "chunk_size_tokens")
    positive_integer(max_recommendations, "max_recommendations")
    if isinstance(overlap_tokens, bool) or not isinstance(overlap_tokens, int) or not 0 <= overlap_tokens < chunk_size_tokens:
        raise ValueError("overlap_tokens must be an integer from 0 to chunk_size_tokens - 1.")
    if model is not None and model_config is not None:
        raise ValueError("Supply model or model_config, not both.")
    runner = model if model is not None else GemmaModel(model_config)
    if runner.config.model_id != MODEL_ID:
        raise ExtractionError(f"Task 1 requires exactly {MODEL_ID}.")
    run = ExtractionResult()
    try:
        paths = yaml_output_paths(sources, output_dir)
        ensure_yaml_destinations_available(paths)
        checkpoint_path = paths[0].parent / "task1-checkpoint.jsonl"
        if resume and not checkpoint_path.is_file():
            raise OutputError("No checkpoint exists to resume in this output directory.")
        if not resume and checkpoint_path.exists():
            raise OutputError("A checkpoint already exists; use --resume with the same settings "
                              "or choose a new output directory.")
        run.log_path = write_llm_outputs_log([], paths[0].parent / "llm_outputs.txt")
    except OutputError as exc:
        raise ExtractionRunError(f"Output preparation failed: {exc}", run) from exc
    try:
        runner.load()
    except ModelError as exc:
        raise ExtractionRunError(f"Gemma setup failed: {exc}", run) from exc

    # Plan both inputs before generating: a bad budget on the second input should
    # not waste generation on the first. Reserve the exact retry suffix as well.
    for document in sources:
        try:
            chunks = chunk_document(
                document, runner.tokenizer, context_window=runner.context_window,
                max_input_tokens=runner.config.max_input_tokens,
                max_new_tokens=runner.config.max_new_tokens,
                chunk_size_tokens=chunk_size_tokens, overlap_tokens=overlap_tokens,
                prompt_suffix=RETRY_SUFFIX,
                max_recommendations=max_recommendations,
            )
        except ValueError as exc:
            raise ExtractionRunError(
                f"Input {document.input_position} ({document.filename}): chunk planning failed: {exc}", run,
            ) from exc
        run.documents.append(DocumentExtraction(document, tuple(chunks)))
        LOGGER.info("Input %d/2 (%s): planned %d chunks", document.input_position, document.filename, len(chunks))

    try:
        run.checkpoint_path = paths[0].parent / "task1-checkpoint.jsonl"
        checkpoint = Checkpoint(run.checkpoint_path, run_fingerprint(run, runner.config),
                                run.log_path, resume=resume)
        run.records.extend(checkpoint.records)
    except OutputError as exc:
        raise ExtractionRunError(str(exc), run) from exc

    for document in run.documents:
        for strategy in BUILDERS:
            for number, chunk in enumerate(document.chunks, 1):
                document.extractions.extend(_extract_with_fallback(
                    runner, document, chunk, number, strategy, run, checkpoint,
                ))
    for document in run.documents:
        document.elements = consolidate_kdes(
            (element for extraction in document.extractions for element in extraction.elements),
            source_text=document.document.text,
        )
        LOGGER.info(
            "Input %d/2 (%s): consolidated %d KDEs",
            document.document.input_position, document.document.filename, len(document.elements),
        )
    try:
        run.yaml_paths = write_kde_yaml_files(sources, [d.elements for d in run.documents], output_dir)
    except OutputError as exc:
        raise ExtractionRunError(f"YAML output failed: {exc}", run) from exc
    for document, path in zip(run.documents, run.yaml_paths):
        document.yaml_path = path
    run.complete = True
    run.publish_dictionary()
    LOGGER.info("Extraction completed: YAML=%s; log=%s; %d invocations", run.yaml_paths, run.log_path, len(run.records))
    return run
