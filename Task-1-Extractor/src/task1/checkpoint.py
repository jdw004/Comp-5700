"""Append-only local checkpoints for resuming completed model invocations."""
from dataclasses import asdict
import hashlib
import json
import logging
import os
from pathlib import Path

from .model import ModelConfig
from .json_decoding import DECODING_VERSION
from .outputs import OutputError, _format_record
from .prompts import BUILDERS, RETRY_SUFFIX
from .quality import VALIDATION_VERSION
from .schemas import ExtractionRecord, ExtractionResult

LOGGER = logging.getLogger(__name__)

def run_fingerprint(run: ExtractionResult, config: ModelConfig) -> str:
    """Bind cached responses to exact inputs, chunk plan, prompts and settings."""
    payload = {
        "version": 1, "quality_validation_version": VALIDATION_VERSION,
        "json_decoding_version": DECODING_VERSION, "config": asdict(config),
        "prompts": {key: builder("{document_name}", "{document_text}")
                    for key, builder in BUILDERS.items()},
        "retry": RETRY_SUFFIX,
        "documents": [
            {"source": asdict(item.document), "chunks": [asdict(c) for c in item.chunks]}
            for item in run.documents
        ],
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


class Checkpoint:
    """Persist actual records, validating their matching TEXT log on resume.

    A partial final JSONL line after an abrupt termination is removed only after
    earlier records and the manifest validate. Its TEXT entry, if any, remains.
    That incomplete invocation is rerun rather than assumed successful.
    """

    def __init__(self, path: Path, fingerprint: str, log_path: Path, *, resume: bool):
        self.path = path
        self.records: list[ExtractionRecord] = []
        self.successes: dict[tuple[int, str, int], int] = {}
        self.part_successes: dict[tuple[int, str, int, str], int] = {}
        self.invalid_retries: dict[tuple[int, str, int, str], int] = {}
        header = {"task1_checkpoint": 1, "fingerprint": fingerprint}
        try:
            if not resume:
                with path.open("x", encoding="utf-8") as stream:
                    stream.write(json.dumps(header) + "\n")
                    stream.flush()
                    os.fsync(stream.fileno())
                return
            data = path.read_bytes()
            lines = data.splitlines(keepends=True)
            if not lines or json.loads(lines[0]) != header:
                raise ValueError("inputs, settings or prompt templates differ from this checkpoint")
            log = log_path.read_bytes().decode("utf-8")
            log_offset = 0
            valid_bytes = len(lines[0])
            for index, line in enumerate(lines[1:], 1):
                if index == len(lines) - 1 and not line.endswith(b"\n"):
                    break
                values = json.loads(line)
                values["pages"] = tuple(values["pages"])
                values["recoveries"] = tuple(values["recoveries"])
                record = ExtractionRecord(**values)
                block = _format_record(record)
                found = log.find(block, log_offset)
                if found < 0:
                    raise ValueError("checkpoint record is missing from the TEXT execution log")
                log_offset = found + len(block)
                self.records.append(record)
                self._index(record, len(self.records) - 1)
                valid_bytes += len(line)
            if valid_bytes < len(data):
                LOGGER.warning("Discarding an incomplete final checkpoint line in %s; "
                               "its invocation will be rerun and the TEXT log is preserved.", path)
                with path.open("r+b") as stream:
                    stream.truncate(valid_bytes)
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            raise OutputError(f"Cannot {'resume' if resume else 'create'} checkpoint {path}: {exc}. "
                              "Use the same settings with --resume, or choose a new output directory.") from exc

    def append(self, record: ExtractionRecord) -> None:
        """Called after the corresponding TEXT entry has been flushed."""
        try:
            with self.path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(asdict(record), ensure_ascii=True) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
            self.records.append(record)
            self._index(record, len(self.records) - 1)
        except OSError as exc:
            raise OutputError(f"Cannot save checkpoint {self.path}: {exc}") from exc

    def _index(self, record: ExtractionRecord, index: int) -> None:
        key = (record.input_position, record.prompt_type, record.chunk_number)
        if record.status in {"valid", "valid-recovered"}:
            if record.subchunk:
                self.part_successes[(*key, record.subchunk)] = index
            else:
                self.successes[key] = index
        elif record.status == "invalid" and record.attempt == 2:
            self.invalid_retries[(*key, record.subchunk)] = index
