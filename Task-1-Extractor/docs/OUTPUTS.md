# KDE consolidation, YAML outputs, and TEXT logs

Successful `extract_kdes_with_gemma` calls now consolidate both documents and
write exactly two document-specific YAML files plus `llm_outputs.txt`. The default
directory is `outputs/`; pass `output_dir="outputs/pair1"` to select another.
Directories are created automatically. Original per-chunk results remain in
memory alongside the consolidated collection.

## Deterministic consolidation

`consolidate_kdes(elements, source_text=...)` in `src/task1/consolidation.py`:

1. Rejects invalid elements, empty names, malformed requirements, and KDEs with
   no usable requirements.
2. Normalizes KDE comparison names using Unicode NFC, collapsed whitespace, and
   case folding. Prose underscores become spaces and grammatical possessive
   endings (`'s`/`’s`) are removed; other punctuation is retained. Paths, tokens
   starting with a hyphen, and backtick-quoted identifiers retain spelling and case. Only exact matches
   after this normalization merge; there is no fuzzy matching, synonym table,
   stemming, or automatic singular/plural grouping.
3. Deduplicates requirement strings using NFC and whitespace normalization while
   preserving case, identifiers, flags, values, and punctuation.
4. Retains an actual requirement string verbatim for each comparison key. If
   several whitespace-equivalent variants exist, the lexicographically smallest
   original is chosen. The displayed KDE name is the lexicographically smallest
   whitespace-cleaned original name.
5. Sorts KDEs by normalized name and requirements by their normalized comparison
   strings. The result is independent of input, strategy, and chunk arrival order.

The integrated pipeline passes the complete source document text to consolidation.
Each retained requirement must match a complete actionable source directive after
NFC/whitespace normalization and known page-continuation handling. Each KDE's
resource and setting words require local evidence in that directive. Unsupported
text and copied few-shot demonstrations are
excluded, with exclusion counts logged through standard Python logging. No
replacement requirements are invented. The standalone helper allows omitted
`source_text` for already-grounded inputs, but the extraction pipeline always
supplies it.

This check is deliberately conservative: paraphrases, unfamiliar aliases and
uncertain page continuations can be rejected even when semantically supported.
Lexical association checks do not prove semantic correctness or extraction
completeness. Similar but differently named concepts can remain separate. See
[the acceptance policy](QUALITY_VALIDATION.md) and [accuracy review](ACCURACY_REVIEW.md).

Raw model responses and per-chunk elements are retained unchanged for inspection.
If either document has no usable KDEs after consolidation, the run raises
`ExtractionRunError`, retains its TEXT log, and publishes neither YAML file.

## YAML files

`write_kde_yaml_files(documents, elements_by_document, output_dir)` takes exactly
two documents and their consolidated collections. In input order it returns two
`Path` objects. For different stems, filenames are:

```text
docker-cis-v0-kdes.yaml
docker-cis-v1-kdes.yaml
```

For equal stems, including identical inputs, names use deterministic suffixes:

```text
docker-cis-v1-input1-kdes.yaml
docker-cis-v1-input2-kdes.yaml
```

Stem comparisons use NFC and case folding to prevent collisions on common
case-insensitive filesystems. The source stem is retained in each filename;
basenames prevent paths in a manually created document name from escaping the
output directory.

The only top-level keys are `element1`, `element2`, and so on. Each entry contains
exactly `name` and `requirements`, with requirements represented as a list of
strings. This illustrative schema is documentation only:

```yaml
element1:
  name: KDE name
  requirements:
    - requirement with its original identifier
```

PyYAML's `yaml.safe_dump` writes UTF-8 with deterministic insertion order and
readable block formatting. Both files are staged and reloaded with
`yaml.safe_load`, checked against the exact schema and original payload, then
published and rechecked. Publication uses exclusive hard links within the output
directory so a competing writer cannot cause an existing target to be overwritten.
The destination filesystem must support hard links. A normal failure rolls back
files published by that call; an abrupt process/OS termination can leave a
partial pair. Cleanup failures are explicitly reported.

Existing target YAML files are refused before model loading. Choose a new output
directory for another run. Unrelated existing files are preserved; a successful
call creates exactly two new YAML outputs, without deleting previous runs.

## Required TEXT logging function

```python
from src.task1 import write_llm_outputs_log

# For independently collected records; integrated extraction already logs them.
path = write_llm_outputs_log(extraction_records, "outputs/extra-log.txt")
```

The function appends records in supplied order. Repeated calls preserve earlier
records; submit each batch once to avoid logging it twice. Each record includes
the required literal field labels:

```text
LLM Name
google/gemma-3-1b-it

Prompt Used
<exact prompt>

Prompt Type
<zero-shot, few-shot, or chain-of-thought>

LLM Output
<actual raw output>
```

Clear separators distinguish records. Additional fields retain source filename,
input position, chunk number/total, pages, attempt number, retry flag, parsing
status, response availability, timestamp, finish reason, token counts, recovery
operations, errors, and the rendered chat prompt.

The prompt and raw response are not stripped, reformatted, or replaced with the
merged YAML content. A generation error without a returned response has an empty
`LLM Output` field and `Response Returned: no` in its metadata; no response is
invented. Empty record collections create an empty file or leave an existing log
unchanged, without fabricated invocations.

The integrated extractor creates the log before loading and appends/flushes each
attempt as soon as validation completes, including the original invalid output
and its retry. Persistent parsing errors, generation failures, or later YAML
errors retain records already written. Setup failures can leave an empty log.
If logging itself fails, extraction stops, the exception retains records in
memory, and the run is not reported as successful. A log from a previous failed
run is preserved and appended to if that directory has no conflicting YAML files.

## Result and failure information

- `result.documents[i].elements`: consolidated KDEs for that input position.
- `result.documents[i].extractions`: unchanged raw per-chunk validated elements.
- `result.documents[i].yaml_path`: the document's YAML file.
- `result.yaml_paths`: the two output files in input order.
- `result.log_path`: the TEXT log path.
- `result.records`: all attempts in this run, including retries and failures.
- `result.complete`: true only after inference, consolidation, logging, and both
  YAML publications succeed.

On failure, the same information accumulated so far is available through
`ExtractionRunError.partial_result`; `complete` remains false. `log_path` may be
None if output preparation failed. `yaml_paths` remains empty if the pair could
not be published successfully.

## Verification

```bash
python -m pytest -q
python -m pytest -q --continue-on-collection-errors
```

Tests cover normalization, preserved wording and identifiers, distinct security
concepts, source grounding, invalid KDEs, deterministic ordering, identical-file
inputs, YAML schema and reload checks, output failures, exact log fields, appended
batches, all document/strategy/chunk invocations, retries, and persisted failures.
They create simulated output files only in temporary test directories; production
extractor code uses the real Gemma wrapper.

See the [README verification status](../README.md#verification-in-the-development-environment)
for current test results and dependency blockers. No real-model YAML files or
invocation logs have been generated or claimed in this environment. The existing
`outputs/` directory contains no simulated deliverables. PyYAML is listed in
`requirements.txt`.
