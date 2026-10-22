# Task 1: Docker CIS extractor

This directory contains Task 1 only. From the repository root, run
`cd Task-1-Extractor` before using the commands below. On this Windows computer,
use `..\.venv\Scripts\python.exe` or the GPU launcher described below.

## Completed Task 1 deliverables

The complete v0/v1 Gemma run finished on October 21, 2026 using an RTX 3070.
The reviewed deliverables are in [submission/v0-v1](submission/v0-v1/README.md):

- [v0 YAML](submission/v0-v1/docker-cis-v0-kdes.yaml): 148 KDEs, 186 requirement associations.
- [v1 YAML](submission/v0-v1/docker-cis-v1-kdes.yaml): 158 KDEs, 207 requirement associations.
- [Unchanged TEXT model log](submission/v0-v1/llm_outputs.txt): all 1,955 real calls.
- [Review evidence](submission/v0-v1/review.json): hashes, completed passes, title coverage, and omissions.
- [PROMPT.md](PROMPT.md): all three exact executable prompt templates.

All six required functions and their tests are mapped in the table below.
The complete offline suite passes **492 tests on Windows**, without exclusions.
The YAML review rejects copied instruction lead-ins, bare instruction verbs,
and shell commands used as KDE names. It reuses the original model responses;
it does not claim new inference or perfect extraction recall. See the
[completed-run review](docs/COMPLETED_RUN_REVIEW.md) before using these results.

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

The completed Windows run is exported in `submission/v0-v1/`. Its original
local checkpoint remains in `outputs/windows-gpu-v0-v1/`; it is not required to
read the submission. Use a fresh output directory for another complete run.
Checkpoint fingerprints bind the validation policy as well as prompts/settings;
the reviewed policy 7 requires a fresh run, rather than resuming the policy-6
inference checkpoint. The review script replays existing responses explicitly.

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

### Historical development verification

Earlier macOS run attempts, excerpt benchmarks, and quality investigations are
preserved in [FINAL_VERIFICATION.md](docs/FINAL_VERIFICATION.md),
[EXTRACTION_RUN_REVIEW.md](docs/EXTRACTION_RUN_REVIEW.md), and
[ACCURACY_REVIEW.md](docs/ACCURACY_REVIEW.md). They describe historical results.
The [completed Windows run](docs/COMPLETED_RUN_REVIEW.md) supersedes their
pending-run status; the original evidence has not been rewritten.

## Windows GPU run (this computer)

The repository-root `.venv` uses Python 3.12 and CUDA-enabled PyTorch 2.10.0
(CUDA 12.8). It was created using the Python runtime bundled with Codex, so keep
that runtime installed. The RTX 3070 is the intended device. Activation is not
required when using the explicit executable or launcher below.

From the repository root, authenticate after accepting access for
`google/gemma-3-1b-it` on Hugging Face:

```powershell
.\.venv\Scripts\hf.exe auth login
```

From `Task-1-Extractor`, run the full v0/v1 extraction:

```powershell
powershell -ExecutionPolicy Bypass -File .\run-gpu.ps1
```

The launcher forces CUDA, stores model weights in `.cache/huggingface`, and uses
the default chunk/generation settings. Outputs go to
`outputs/windows-gpu-v0-v1`. For a new run interrupted under the same code/settings, reuse completed calls:

```powershell
powershell -ExecutionPolicy Bypass -File .\run-gpu.ps1 -Resume
```

Use `-Pdf1`, `-Pdf2`, and `-OutputDirectory` for another pair or a fresh run.
A completed run already has final YAML files; choose another output directory
to run it again. Keep the computer awake while extraction is running.

To recreate the CUDA environment with a normal Python 3.12 installation, run from
the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install torch==2.10.0 --index-url https://download.pytorch.org/whl/cu128
.\.venv\Scripts\python.exe -m pip install -r Task-1-Extractor/requirements.txt
```

The exact packages used for the completed run are recorded in
[requirements-windows-gpu.txt](requirements-windows-gpu.txt). Install the CUDA
PyTorch wheel first as above, then use that file for the remaining pinned packages.
