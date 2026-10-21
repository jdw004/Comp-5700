# Task 1: Docker CIS extractor

This directory contains Task 1 only. From the repository root, run
`cd Task-1-Extractor` before using the commands below. The project's existing
root `.venv` was left in place; if you use it, activate `../.venv/bin/activate`
from here. The existing Homebrew `python3` installation continues to work.

This Python application takes exactly two Docker CIS Benchmark PDFs and extracts
key data elements (KDEs) and their security requirements using the local
`google/gemma-3-1b-it` instruction model. It executes three prompting approaches
on every document chunk, consolidates their results, and writes one YAML file per
input plus a TEXT log of every model invocation.

The repository contains `docker-cis-v0.pdf`, `docker-cis-v1.pdf`, and
`docker-cis-v2.pdf`. Any pair is supported, including the same PDF twice. The
extractor does not depend on particular version names or hardcoded requirements.
The original project assignment is preserved in [docs/ASSIGNMENT.md](docs/ASSIGNMENT.md).
This implementation covers Task 1 only.

## Installation

Use Python 3.10 or newer; development checks used Python 3.11. From the repository
Task 1 directory:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

On Windows, activate with `.venv\Scripts\activate` instead. Dependencies are
PyMuPDF (reads PDF text and creates test PDFs), PyYAML (writes and validates YAML),
PyTorch and Transformers (local Gemma inference), and pytest (tests). Installing
these dependencies does not itself download Gemma weights. The first extraction
loads/downloads the model through Hugging Face.

For unit tests alone, a smaller environment is sufficient:

```bash
python -m pip install 'PyMuPDF>=1.24.3,<2' 'PyYAML>=6,<7' 'pytest>=8,<10'
python -m pytest -q
```

Tests use mocked framework loading and inference, so they do not need PyTorch,
Transformers, Hugging Face authentication, model weights, or internet access once
the test dependencies are installed. PDF tests use real, temporary PyMuPDF files.

## Gemma access

Open the [required model page](https://huggingface.co/google/gemma-3-1b-it), sign in,
and accept its access/license terms. Authenticate the same authorized account:

```bash
hf auth login
```

If your installed Hugging Face Hub version provides the older CLI, use
`huggingface-cli login`. Enter a read token interactively or set `HF_TOKEN`
privately in your environment. Never put a token in source code, command examples,
or committed files. A successful login alone does not grant gated model access;
the account also needs the model's license approval.

The application reports missing dependencies, gated access, download/cache
problems, unavailable devices, and inference errors with setup guidance. It never
switches checkpoints or supplies substitute extraction results.

## Run the application

The existing local submission run can be resumed from this directory with:

```bash
caffeinate -i -s python3 -u -m src.task1 docker-cis-v0.pdf docker-cis-v1.pdf \
  --output-dir outputs/submission-v0-v1 --local-files-only --resume \
  --chunk-size-tokens 3600 --max-recommendations-per-chunk 16 \
  --max-input-tokens 12288 --max-new-tokens 3072
```

Its checkpoint was migrated for the directory move after verifying the original
inputs and chunk plan. The saved invocation records and TEXT log are unchanged.
`caffeinate` is built into macOS; keep the Mac plugged in with its lid open.
This local checkpoint is ignored by Git. A fresh clone should start a new run
without `--resume`.

Run from `Task-1-Extractor/` with your Python environment available:

```bash
python -m src.task1 docker-cis-v0.pdf docker-cis-v1.pdf --output-dir outputs
python -m src.task1 --help
```

Example with explicit settings:

```bash
python -m src.task1 docker-cis-v1.pdf docker-cis-v2.pdf \
  --output-dir outputs/v1-v2 \
  --device cpu \
  --cache-dir .cache/huggingface \
  --max-input-tokens 4096 \
  --max-new-tokens 1024 \
  --chunk-size-tokens 900 \
  --overlap-tokens 64
```

Same-document inputs remain separate input positions:

```bash
python -m src.task1 docker-cis-v0.pdf docker-cis-v0.pdf --output-dir outputs/same
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--output-dir` | `outputs` | YAML and TEXT destination; created automatically |
| `--device` | `auto` | `auto`, `cuda`, `mps`, or `cpu` |
| `--cache-dir` | Hugging Face default | Directory for cached tokenizer/model files |
| `--max-input-tokens` | `4096` | Complete chat input budget, including instructions |
| `--max-new-tokens` | `1024` | Maximum generated tokens per invocation |
| `--chunk-size-tokens` | `900` | Maximum source tokens in each chunk |
| `--overlap-tokens` | `64` | Maximum overlap; must be smaller than chunk size |
| `--local-files-only` | off | Use an already downloaded model without network access |
| `--max-recommendations-per-chunk` | `4` | Cap numbered recommendations in dense checklists |
| `--resume` | off | Reuse completed invocations from a matching checkpoint |
| `--model-id` | `google/gemma-3-1b-it` | Only the required checkpoint is accepted |
| `--quiet` | off | Hide INFO progress; retain warnings and the final summary |

Progress identifies each document, prompt method, chunk, and attempt. On success,
the application prints both YAML paths, the TEXT log path, pages, chunks, KDE
counts, requirement associations, invocation/retry counts, and token totals.
A requirement associated with two KDEs counts as two associations.

Exit status is `0` on success, `1` for extraction/setup/output failures, `2` for
invalid command arguments, and `130` for an interrupted extraction. Existing
target YAML files are refused before model loading; select a fresh output
directory for a new run. The log is appended, preserving earlier failed attempts
if you resume in the same directory. Each new run writes `task1-checkpoint.jsonl`
alongside the log. After an interruption or failure, repeat the exact command
with `--resume`. Completed valid calls are reused; failed calls are rerun with
one bounded retry. Inputs, settings, prompt templates and chunk plans must match.
A changed prompt or configuration requires a fresh output directory. Checkpoints
are validated against the retained TEXT log and responses are parsed again.

The original failed run predates checkpoints and uses older prompts, so start the
fixed version in a fresh directory:

```bash
python3 -m src.task1 docker-cis-v0.pdf docker-cis-v1.pdf --output-dir outputs/fixed --local-files-only
# Only after a failed/interrupted run, repeat with --resume:
python3 -m src.task1 docker-cis-v0.pdf docker-cis-v1.pdf --output-dir outputs/fixed --local-files-only --resume
```

## Inputs and processing

1. `validate_and_extract_pdfs` checks exactly two readable regular files, `.pdf`
   extensions, PDF integrity, and extractable text. It rejects empty, malformed,
   password-protected, or wholly scanned/image-only PDFs. Every page is extracted;
   page markers, offsets, headings, numbered requirements, and technical text are
   retained where the PDF's text layer permits. Individual blank/image-only pages
   are retained with a warning. Returned `Document` objects include filename,
   resolved path, text, page records, and input position.
2. A single `GemmaModel` loads `AutoTokenizer` and `AutoModelForCausalLM`, applies
   the checkpoint's chat template, and reuses the weights across both documents
   and all prompts. It uses evaluation/inference mode and greedy decoding, and
   decodes only newly generated tokens. A mild repetition penalty (1.05) and
   a stopping guard detect long exact token loops; stopped output is rejected,
   never treated as a complete extraction.
3. The actual tokenizer measures each candidate chunk inside all three complete
   prompts, including chat tokens and retry instructions. Chunking reserves the
   generated-output budget within the checkpoint's context window, prefers
   headings/numbered requirements and paragraph boundaries, and retains page and
   section metadata. Every character of extracted source text is covered. No
   silent input truncation is used; inadequate budgets raise an error. Dense
   checklists are also capped at four numbered recommendations per chunk by
   default to keep response size manageable. This increases invocation counts.
   Empty checklist-box glyphs are removed during PDF text cleanup.
4. Each document runs zero-shot on every chunk, then few-shot on every chunk,
   then chain-of-thought on every chunk. Responses must match the JSON schema
   below. Strict parsing also supports surrounding Markdown fences and a leading
   BOM. A narrow recovery can insert up to four missing closing brackets when
   quoted values are complete; it never changes names or requirement text and
   still requires strict JSON/schema validation. Invalid JSON, invalid schema,
   an empty response, or output reaching the
   generation limit or a detected repetitive token loop gets one real model retry.
   If both attempts fail, large chunks are automatically split into smaller pieces.
   Every piece must finish; subdivision is bounded, and persistent small-chunk
   failure still stops the run. All failed and successful calls remain in the log.
   Resume reuses completed pieces without treating one child as the whole chunk.
5. Results are consolidated and two YAML files are validated, written, and loaded
   again to verify the schema and content. No final YAML pair is published if a
   document has no valid source-supported KDEs.

The intermediate JSON schema is:

```json
{
  "elements": [
    {
      "name": "KDE name",
      "requirements": ["requirement text", "another requirement"]
    }
  ]
}
```

Each name must be a nonempty string; each requirements value must be a nonempty
list of nonempty strings. Extra fields are rejected. An empty `elements` list is
valid for an individual chunk, but an empty final document collection is an error.

## Three prompt approaches

- **Zero-shot:** defines KDEs as meaningful security entities, settings, resources,
  and configuration concepts, and requests all associated requirements without
  demonstrations.
- **Few-shot:** adds two clearly fictional Docker security demonstrations showing
  multiple KDEs and multiple requirements per KDE. Examples are explicitly
  excluded from actual document output.
- **Chain-of-thought:** specifies stages for identifying requirements, finding
  security concepts, mapping associations, and checking duplicates and source
  support. Only the final JSON is requested as visible output.

All methods use the same schema and request source quotations with requirement
identifiers. [PROMPT.md](PROMPT.md) contains exactly the three corresponding
sections with document-name and chunk-text placeholders. The executable templates
in `src/task1/prompts.py` are the single source of truth. Regenerate the document
when templates change:

```bash
python -m src.task1.prompts
```

Tests verify that PROMPT.md matches those templates exactly.

Generation also constrains token choices to the required JSON object/array
structure, preventing missing fields and string items where KDE objects are
required. Gemma still chooses every KDE name and requirement value. Schema and
source validation remain mandatory, and token-limit/repetition failures still
receive only the bounded retry. This uses the existing PyTorch/Transformers
installation, with no additional package. See
[model and decoding details](docs/MODEL_AND_CHUNKING.md).

## Consolidation and output formats

KDE names are compared after Unicode NFC normalization, whitespace normalization,
and prose case folding. Prose underscores become spaces and grammatical
possessives (`'s`/`’s`) are removed. Spelling and case in paths, flags, and
backtick-quoted identifiers are retained. Only identical normalized names merge; synonyms and similar concepts
are not guessed. Requirements are compared case-sensitively after NFC/whitespace
normalization, keeping identifiers and technical values distinct. An original
requirement string is retained verbatim. Stable sorting and deterministic display
name selection make consolidation independent of result arrival order.

Schema-placeholder names such as `KDE` and `example KDE` are excluded. Each
requirement must match a complete actionable source directive, and each KDE's
resource/setting words must be supported by that directive. Explanatory audit
text, line fragments, unsupported associations and ambiguous source matches are
excluded. A uniquely matched complete body may restore its existing source ID
and assessment label; fragments are never completed. See the
[quality acceptance policy](docs/QUALITY_VALIDATION.md) for rules and limitations.

The extractor now returns a dictionary subclass: `result["input1"]` and
`result["input2"]` directly contain each `elementN -> name/requirements` mapping.
`result.to_dict()` returns a plain built-in dictionary. The mappings equal the
corresponding YAML contents; logs and paths remain metadata attributes.

For the first CLI example, outputs are:

```text
outputs/docker-cis-v0-kdes.yaml
outputs/docker-cis-v1-kdes.yaml
outputs/llm_outputs.txt
outputs/task1-checkpoint.jsonl
```

For the same PDF twice, filenames are `docker-cis-v0-input1-kdes.yaml` and
`docker-cis-v0-input2-kdes.yaml`. Matching stems from different directories also
receive positional suffixes. Exactly one YAML is produced per input position.

The YAML shape below is illustrative, not a claimed model extraction:

```yaml
element1:
  name: KDE name
  requirements:
    - Requirement text with its source identifier
    - Another requirement for the same KDE
element2:
  name: Another KDE
  requirements:
    - Requirement text
```

There is no top-level metadata. Serialization uses UTF-8 and `yaml.safe_dump`;
validation reloads with `yaml.safe_load`. Both files are staged and checked before
publication, and normal write failures roll back any files published by that call.

The UTF-8 TEXT log contains a separated record per model invocation with these
assignment fields:

```text
LLM Name
google/gemma-3-1b-it

Prompt Used
<exact prompt>

Prompt Type
<zero-shot, few-shot, or chain-of-thought>

LLM Output
<raw response>
```

Each record also includes source filename, input position, chunk/total, page
numbers, attempt/retry information, parsing status, timestamp, token counts,
termination reason, errors, and the rendered chat prompt. Failed responses are
logged before retrying; logs are flushed after each invocation. Model setup
failure creates no fabricated invocation records. Test responses and artifacts
exist only in temporary test directories.

## Tests and implementation map

```bash
python -m pytest -q
```

The suite covers all six required functions plus chunk boundaries, model reuse,
CPU/CUDA/MPS handling, invalid PDFs, same-document inputs, duplicate KDEs,
malformed/empty responses, bounded retries, YAML validation, exact logging, and
CLI success/failure paths. Full CLI tests retain real PDF parsing, prompt
construction, chunking, consolidation, and file serialization while mocking the
framework/model boundary. No model is downloaded by tests.

| Required function | Implementation | Tests |
| --- | --- | --- |
| `validate_and_extract_pdfs` | `src/task1/pdf.py` | `tests/test_pdf.py` |
| `build_zero_shot_prompt` | `src/task1/prompts.py` | `tests/test_prompts.py` |
| `build_few_shot_prompt` | `src/task1/prompts.py` | `tests/test_prompts.py` |
| `build_chain_of_thought_prompt` | `src/task1/prompts.py` | `tests/test_prompts.py` |
| `extract_kdes_with_gemma` | `src/task1/extractor.py` | `tests/test_extractor.py` |
| `write_llm_outputs_log` | `src/task1/outputs.py` | `tests/test_outputs.py` |

The entry point is `src/task1/__main__.py`; argument handling and summaries live
in `src/task1/cli.py`. Additional tests are in `tests/test_cli.py` and
`tests/test_cli_pipeline.py`. Further implementation details are in
[model/chunking](docs/MODEL_AND_CHUNKING.md), [extraction](docs/EXTRACTION.md), and
[output](docs/OUTPUTS.md) documentation.

## Hardware and limitations

Automatic device selection prefers CUDA, then Apple Silicon MPS, then CPU. CUDA
uses bfloat16 where supported, otherwise float16. CPU and MPS use conservative
float32. CPU processing of long benchmarks with three prompts per chunk can be
slow. Both model weights and generation caches consume memory; reduce input/chunk
sizes or output limits if memory is constrained. Explicitly choosing an unavailable
device fails with guidance. Greedy decoding improves repeatability, but results
can still vary across framework versions and hardware.

PyMuPDF reads text layers; this implementation does not perform OCR. Complex PDF
layouts may extract in imperfect reading order, and repaired/corrupt PDFs are
rejected. Chunk overlap helps preserve context but cannot guarantee model recall.
The 1B model can omit or misclassify requirements. The source-unit and association policy rejects incomplete directives and local
evidence mismatches. It can also reject legitimate synonyms, aliases or unusual
wording; it is not a general semantic proof. Review the
YAML against the source and raw logs before relying on it. Conservative name
matching may leave synonymous KDEs separate.

Output publication requires a filesystem supporting hard links. An abrupt OS or
process termination during publication can leave a partial pair. Logs retain
full input prompts and responses, so they can be large for long benchmarks.

### Verification in the development environment

See [the final verification report](docs/FINAL_VERIFICATION.md) for the exact
commands, genuine smoke-test attempt, input fingerprints, and Task 1 rubric audit.

The dependencies are installed in Homebrew Python 3.11.7. After the accuracy,
quality and dictionary-interface fixes, `python3 -m pytest -q` reports
**485 passed, 5 warnings**. The warnings are PyMuPDF/SWIG deprecation notices, not test failures.
This includes the previously blocked PDF and CLI pipeline tests. Model inference
is mocked in the unit tests; no model weights are downloaded by them.

The [real chunk-size comparison](docs/CHUNK_BENCHMARK.md) tested larger chunks
with all three prompts. Faster dense-case runs lost requirement coverage; no
larger configuration was adopted. Complete two-PDF outputs remain outstanding.

Real PDF validation/extraction also succeeded for v0/v1 (288 and 293 pages,
respectively) and v0/v0. Page offsets reconstructed the entire extracted text.
PROMPT.md still matches the executable templates exactly.

The installed packages are under `/opt/homebrew/lib/python3.11/site-packages`,
not the project's `.venv`. These separate command runs do not retain shell
activation. Use `python3` for the current installation; for a separately populated
virtual environment, call `.venv/bin/python` explicitly instead of relying on
activation carrying across commands.

The first real extraction has now loaded `google/gemma-3-1b-it` on MPS and
completed 95 zero-shot chunks of v0. It stopped at chunk 96 when both attempts
reached the 1,024-token response limit. The original `outputs/llm_outputs.txt`
contains all 100 invocations. No final YAML files were published, and the other
prompt strategies and v1 were not reached. See the
[real extraction review](docs/EXTRACTION_RUN_REVIEW.md) for counts and concrete
quality findings. All-strategy execution on both complete PDFs and final KDE
accuracy remain unverified; passing unit tests does not establish them.


Earlier execution fixes passed a real CPU regression covering the formerly failed
section: 14 smaller chunks across all three methods, 42 validated combinations
and 46 actual calls. A separate real pipeline run on v0 page 13 and v1 page 16
produced two YAML files and a complete seven-invocation log (one retry). After
placeholder filtering, checkpoint resume reused all six successes and produced
reviewed YAMLs with three KDEs each in `.cache/verification/two-page-reviewed/`.
These are explicitly **page excerpts**, not completed full-benchmark outputs.
Those historical reviewed YAMLs used the older substring-only checks and contain
the audit explanation reported in the subsequent quality review. They have not
been rewritten or presented as passing the new acceptance policy.


The quality/interface update supersedes the earlier substring-only acceptance
checks above. Explanations such as “This should return whether the configured
root directory is a mount point.” and fragments such as `root:root (Manual)` are
now rejected, as are complete instruction sentences used as KDE names. See
[quality validation and dictionary access](docs/QUALITY_VALIDATION.md).
Use a fresh output directory: prompts and checkpoint policy fingerprints changed.
The follow-up cases now retain numeric endings and valid names such as `Audit
logs`, preserve visible qualifications across page boundaries, and reject
uncertain page tails. A real CPU run on v0 page 124 and v1 page 127 completed all
six document/strategy invocations. Its two YAMLs matched the returned dictionaries
and were revalidated after the final fixes; see the linked quality report.
The original failed-run log remains unchanged. The full v0/v1 extraction and
semantic quality review remain outstanding; conservative rejection can also
discard legitimate aliases or unusual wording.

The latest [accuracy and omissions review](docs/ACCURACY_REVIEW.md) audits all
146 calls in the interrupted full run and its section reruns against the complete
source PDFs. It recovers five previously rejected valid associations and rejects
four sentence-shaped KDE names. Source coverage checks using the real tokenizer
include all 117 assessed recommendation titles in each PDF. These are source
coverage checks, not a claim that Gemma extracted every recommendation. No
packages were installed during this review.
