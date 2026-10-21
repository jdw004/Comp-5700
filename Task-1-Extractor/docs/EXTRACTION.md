# Main extraction and structured response parsing

`extract_kdes_with_gemma(documents, ...)` connects the existing PDF document
objects, token-aware chunker, all three prompt generators, real Gemma wrapper,
and JSON/schema validator. It now also consolidates KDEs, writes two YAML files,
and persists a full TEXT invocation log. Raw per-chunk data remains available.
See [OUTPUTS.md](OUTPUTS.md) for merging rules and file conventions.

## Usage

Install the existing `requirements.txt` dependencies and complete the model
license/authentication steps in [MODEL_AND_CHUNKING.md](MODEL_AND_CHUNKING.md).
PyYAML is required for output generation and is included in `requirements.txt`.

```python
import logging

from src.task1 import (
    ExtractionRunError,
    extract_kdes_with_gemma,
    validate_and_extract_pdfs,
)
from src.task1.model import ModelConfig

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
documents = validate_and_extract_pdfs(["docker-cis-v0.pdf", "docker-cis-v1.pdf"])

try:
    result = extract_kdes_with_gemma(
        documents,
        model_config=ModelConfig(
            device="auto",
            max_input_tokens=4096,
            max_new_tokens=1024,
            cache_dir=".cache/huggingface",
        ),
        chunk_size_tokens=900,
        overlap_tokens=64,
        output_dir="outputs/pair1",
    )
except ExtractionRunError as error:
    # Failed responses remain available; this is not a successful extraction.
    print(error)
    print(f"Retained {len(error.records)} attempted-invocation records")
    partial = error.partial_result
    print("Retained log:", partial.log_path)
else:
    print(f"Completed {len(result.records)} model invocations")
    print("YAML files:", result.yaml_paths)
    print("TEXT log:", result.log_path)
    for document_result in result.documents:
        print(document_result.document.filename, len(document_result.chunks))
        for extraction in document_result.extractions:
            print(extraction.prompt_type, extraction.chunk_number)
            for element in extraction.elements:
                print(element.name, element.requirements)
```

Exactly two validated `Document` objects are required; file paths belong in
`validate_and_extract_pdfs`. The extractor does not reopen PDFs. Input order
establishes positions 1 and 2, even when both entries are the same object or an
existing pair is reversed. If needed, it copies the document with an adjusted
position without mutating the original.

The default path instantiates one `GemmaModel` using the mandatory checkpoint
`google/gemma-3-1b-it`. It reuses that wrapper for both documents, every chunk,
every strategy, and retries. A previously loaded wrapper can instead be supplied
as `model=existing_model`; supplying both `model` and `model_config` is an error.
Mocks are used only by tests.

## Execution and retry behavior

Both documents are chunked before inference begins. Chunk planning reserves space
for the largest of the three chat prompts, generated tokens, and the exact
corrective retry suffix from `prompts.py`. The execution order is:

1. First document: zero-shot on every chunk, few-shot on every chunk, then
   chain-of-thought on every chunk.
2. Second document: the same three passes.

INFO logs identify input position, filename, strategy, chunk number/total, and
attempt number. The library does not change the application's logging settings;
the `logging.basicConfig` call above makes progress visible.

Each initial response is parsed and validated. Invalid JSON, invalid schema, or
a response stopped for repetition or the generation token limit triggers one fresh model call
using the original prompt plus the reserved corrective suffix. The original
response remains unchanged in its record. The retry does not append an unbounded
failed response to the context. After a second invalid response, a large source
chunk is repartitioned with the existing tokenizer-aware chunker. Each smaller
piece gets its own initial call and at most one retry. All pieces must succeed;
the failed responses never contribute fabricated or partially repaired output.
Subdivision is limited to four levels and stops at 256 source tokens. Persistent
failure at that limit still raises `ExtractionRunError` without publishing YAMLs.
Page information and source offsets are retained, with overlapping, lossless
source coverage. The TEXT log identifies each child by its `Subchunk` path and
`Source Character Offsets` as well as the original chunk number.

Model setup/inference errors are reported separately. They are not JSON repair
cases and do not trigger the formatting retry. A setup failure produces no
invocation records. A generation call that raises has a `generation-error`
record with `response=None`, meaning no model response was returned.

## JSON parsing

`parse_model_response` in `src/task1/parsing.py` first uses strict JSON parsing.
Automatic recoveries remove a leading byte-order mark or surrounding Markdown
fence, or insert up to four missing closing container delimiters. Delimiter
recovery never changes strings or values, and still requires strict parsing and
schema validation. Unclosed strings, dangling commas/colons and extra closers
remain errors. Length/repetition-stopped generation is rejected before parsing.
Whitespace around valid JSON is accepted normally. Raw output is never overwritten.

The required structure is:

```json
{
  "elements": [
    {
      "name": "KDE name",
      "requirements": ["requirement"]
    }
  ]
}
```

The top-level object must contain exactly `elements`, a list. Every item must
contain exactly `name` and `requirements`. Names must be nonempty strings;
requirements must be nonempty lists of nonempty strings. An empty `elements`
list is allowed because a chunk may contain no security requirements. Whitespace-
only names or requirements are rejected. No types are coerced.

Duplicate JSON property names, NaN/Infinity, extra fields, surrounding prose,
trailing commas, incomplete values, and Python literal syntax are rejected. The
parser does not use `eval`, invent missing fields, or silently discard invalid
items. These failures require the bounded model retry.

The production model additionally uses a token grammar to prevent malformed
JSON structure and missing required fields during generation. It supplies no
KDE names or requirement values. The parser remains an independent check, and
truncated/repeating generations are still rejected. See
[the model wrapper](MODEL_AND_CHUNKING.md) for the decoding policy.

JSON validation is structural. Before YAML publication, consolidation additionally
requires complete source directive units and local KDE association evidence; see
[the quality policy](QUALITY_VALIDATION.md). Neither check proves model recall or
unrestricted semantic correctness. Original names,
wording, order, and duplicates are retained in raw chunk results, while separate
consolidated elements are deduplicated for YAML output.

## Return types and records

`ExtractionResult` is a dictionary subclass. `result["input1"]` and
`result["input2"]` expose the two assignment mappings directly; `result.to_dict()`
returns a detached plain dictionary. Per-document `to_dict()` returns exactly the
corresponding YAML payload. Positions avoid filename collisions. Metadata is kept
in attributes rather than mixed into these mappings:


- `documents`: two `DocumentExtraction` objects in input order.
- `records`: every generation attempt in chronological order, including retries.
- `model_id`: the mandatory checkpoint identifier.
- `yaml_paths`: two validated YAML files, in input order.
- `log_path`: the TEXT invocation log, or None if output preparation failed.
- `complete`: true only if all inference, consolidation, logging, and YAML writing succeeded.

Each `DocumentExtraction` contains the source `document`, planned `chunks`, and
successful `extractions` in strategy/chunk order. Each `ChunkExtraction` contains
its `prompt_type`, one-based `chunk_number`, full `chunk` metadata, tuple of
validated `Element` objects, and `record_index` into the run's records. Only a
successful attempt contributes elements; invalid responses remain in records.
Each document also has consolidated `elements` and its `yaml_path`.

Each `ExtractionRecord` retains source filename and input position, prompt type,
exact prompt string, raw response, rendered chat prompt, chunk number/total,
page numbers, attempt (1 or 2), UTC timestamp, model ID, input/output token counts,
finish reason, parsing status, recovery operations, and an error message if any.
Completed statuses are `valid`, `valid-recovered`, `invalid`,
`generation-error`, or `interrupted`. `pending` is used internally while
generation is in progress. Interrupted generation is logged before the
interrupt propagates to the caller (CLI exit 130).
The prompt passed to `GemmaModel.generate` is distinct from `rendered_prompt`,
which includes the tokenizer's chat-template formatting.

On failure, `ExtractionRunError.partial_result` has `complete=False` and retains
all completed work; `error.records` exposes its invocation records directly.
The extractor raises rather than returning that partial object as success.
Already written invocation records remain in the TEXT log. YAML files are only
published after both documents have usable consolidated KDEs; output write
failures also raise `ExtractionRunError` rather than reporting success.

## Tests and verification

```bash
python -m pytest -q
# Run every collectable test even if another test module has a missing dependency:
python -m pytest -q --continue-on-collection-errors
# Focused new tests:
python -m pytest -q tests/test_extractor.py tests/test_parsing.py
```

Tests exercise the actual orchestrator, chunker, prompt builders, and parser;
framework loading and generation are mocked inside tests. Coverage includes
all strategies on both inputs and multiple chunks, exact record contents,
recovery, retry limits, partial failure records, same-document inputs, output
truncation, model reuse, and preservation of unmerged data.

See the [README verification status](../README.md#verification-in-the-development-environment)
for current test results and real-inference evidence. Unit-test responses are
simulated fixtures only.


## Resuming a failed run

Every real attempt is flushed to `llm_outputs.txt` and then appended to
`task1-checkpoint.jsonl`. Call `extract_kdes_with_gemma(..., resume=True)` or add
`--resume` to the same CLI command. The checkpoint binds responses to exact input
text, positional identity, chunk plan, prompt templates and model settings.
Changed inputs/settings fail explicitly; use a new directory for such a run.
Completed valid calls are reused after matching their TEXT entries and reparsing
JSON. A saved second invalid response triggers deterministic subdivision directly,
without repeating the known failed parent call. Successful child calls are reused;
missing or interrupted siblings still have to finish. Device errors do not trigger
subdivision. Reused calls add no fabricated log entries. Older checkpoints remain
compatible because successful prompts/settings are unchanged and the additional
child metadata is optional for original records. Every child prompt and its source
offsets are checked on resume.
`ExtractionResult.checkpoint_path` identifies the checkpoint. Statistics include
all retained invocations across the resumed run. Existing final YAML files are
still protected from overwriting. A partial last JSONL line from an abrupt stop
is discarded after earlier records validate; the original TEXT log is preserved.
