"""Typed data exchanged between PDF, inference, and output layers."""
from dataclasses import dataclass, field
from pathlib import Path
from collections.abc import Sequence
from copy import deepcopy
from typing import TypedDict

MODEL_ID = "google/gemma-3-1b-it"


class ExtractionError(ValueError):
    """An actionable validation or extraction failure."""


@dataclass(frozen=True)
class Page:
    """One-based page number, extracted text, and offsets in Document.text."""

    number: int
    text: str
    start: int
    end: int


@dataclass(frozen=True)
class Document:
    """An input position with an absolute source path and ordered page records."""

    filename: str
    path: Path
    text: str
    pages: tuple[Page, ...]
    input_position: int


@dataclass(frozen=True)
class Chunk:
    """Exact source slice, page numbers, and nearby section headings.

    start/end are character offsets into Document.text. sections contains the
    most recent heading at start, plus headings beginning inside this chunk.
    """

    text: str
    start: int
    end: int
    pages: tuple[int, ...]
    sections: tuple[str, ...] = ()
    source_filename: str = ""
    input_position: int = 0


@dataclass(frozen=True)
class Element:
    name: str
    requirements: tuple[str, ...]


class KDEEntry(TypedDict):
    name: str
    requirements: list[str]


KDEDictionary = dict[str, KDEEntry]


def elements_to_dict(elements: Sequence[Element]) -> KDEDictionary:
    """Single representation used by the public dictionary API and YAML writer."""
    result: KDEDictionary = {}
    for number, element in enumerate(elements, 1):
        if not isinstance(element, Element) or not isinstance(element.requirements, (tuple, list)):
            raise ExtractionError("Invalid consolidated Element.")
        result[f"element{number}"] = {"name": element.name, "requirements": list(element.requirements)}
    return result


@dataclass
class ExtractionRecord:
    """One generation attempt, including failed validation and model errors.

    response is None if generation failed before a response was returned. The
    prompt and response are retained verbatim; attempt 1 is initial, 2 is retry.
    """

    source_filename: str
    input_position: int
    chunk_number: int
    total_chunks: int
    attempt: int
    prompt_type: str
    prompt: str
    response: str | None
    status: str
    timestamp: str
    rendered_prompt: str = ""
    pages: tuple[int, ...] = ()
    model_id: str = MODEL_ID
    error: str | None = None
    recoveries: tuple[str, ...] = ()
    finish_reason: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    subchunk: str = ""
    source_start: int | None = None
    source_end: int | None = None


@dataclass(frozen=True)
class ChunkExtraction:
    """Validated model data for one strategy/chunk, without merging."""

    prompt_type: str
    chunk_number: int
    chunk: Chunk
    elements: tuple[Element, ...]
    record_index: int


@dataclass
class DocumentExtraction:
    """Source, planned chunks, and successful extractions in execution order."""

    document: Document
    chunks: tuple[Chunk, ...]
    extractions: list[ChunkExtraction] = field(default_factory=list)
    elements: tuple[Element, ...] = ()
    yaml_path: Path | None = None

    def to_dict(self) -> KDEDictionary:
        """Return this input's elementN/name/requirements dictionary snapshot."""
        return elements_to_dict(self.elements)


@dataclass(eq=False, repr=False)
class ExtractionResult(dict[str, KDEDictionary]):
    """Dictionary output keyed by input1/input2, with execution metadata attributes.

    complete is true only when all inference, consolidation, and output writes
    succeeded. Raw chunk extractions and invocation records remain available.
    Dictionary contents are published only on success; metadata never appears
    in the document mappings. to_dict() provides a plain built-in dict snapshot.
    """

    documents: list[DocumentExtraction] = field(default_factory=list)
    records: list[ExtractionRecord] = field(default_factory=list)
    model_id: str = MODEL_ID
    complete: bool = False
    yaml_paths: list[Path] = field(default_factory=list)
    log_path: Path | None = None
    checkpoint_path: Path | None = None

    def publish_dictionary(self) -> None:
        """Expose both completed document mappings together, preserving identity."""
        if not self.complete or len(self.documents) != 2 or any(not d.elements for d in self.documents):
            raise ExtractionError("Cannot expose final dictionaries from an incomplete extraction.")
        payload = {f"input{position}": document.to_dict()
                   for position, document in enumerate(self.documents, 1)}
        self.clear()
        self.update(payload)

    def to_dict(self) -> dict[str, KDEDictionary]:
        """Return a detached built-in dictionary suitable for JSON or downstream use."""
        if not self.complete:
            raise ExtractionError("Cannot expose final dictionaries from an incomplete extraction.")
        return deepcopy(dict(self))
