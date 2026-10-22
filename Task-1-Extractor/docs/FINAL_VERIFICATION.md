# Task 1 final verification

Current Task 1 status: the completed Windows GPU run, policy-7 reviewed YAMLs,
492 passing tests, and known omissions are documented in
[COMPLETED_RUN_REVIEW.md](COMPLETED_RUN_REVIEW.md). The development-run evidence
below is historical and retains its original results.

## Latest status: source accuracy and omission review

The full suite passes **485 tests**, with five PyMuPDF/SWIG deprecation warnings.
No packages were installed. All six required functions remain covered by tests,
including literal TEXT labels, explicit dictionary output, and synchronized base
and retry prompts in the three PROMPT.md sections.

The latest recovery fix splits a persistently invalid large chunk into smaller
pieces using the existing chunker. Two focused regressions verify lossless source
coverage, reuse of completed children after interruption, and refusal to publish
YAMLs if any child still fails. It changes recovery behavior, not the prompts,
model settings or accuracy policy.

The [accuracy review](ACCURACY_REVIEW.md) records the complete-source audit,
replay of 146 historical real calls, newly fixed false rejections and incorrect
KDE names, and real model excerpt checks. It supersedes the quality policy and
status descriptions below. A completed full v0/v1 extraction is still missing;
neither unit tests nor complete tokenizer coverage establish model recall.
See [the current full-document run report](FULL_DOCUMENT_RUN.md) for the new
complete-input execution attempts and their actual completion status.

The subsequent chunk-size benchmark exposed a narrow association false rejection:
`sshd` is now accepted when a complete source requirement refers to the SSH daemon,
and `apparmor` matches `AppArmor` consistently. Fifteen added regression cases
cover those equivalences and their limits. Policy version 6 requires a fresh
directory for the next production extraction.

Eight decoder regressions check whitespace progress without altering quoted
values, and two checkpoint regressions reject changed decoding or quality
policies before generation. The [completed chunk-size comparison](CHUNK_BENCHMARK.md)
records real timings, omissions and failures; it does not establish complete
full-document extraction.

With decoder version 2, real Gemma passed the two selected formerly troublesome
few-shot cases (chunks 65 and 39) on their first attempts, with no retries.
However, source validation retained 0/6 and 4/9 raw associations respectively.
The [full-run report](FULL_DOCUMENT_RUN.md) documents both findings; valid JSON
must not be mistaken for sufficient extraction quality.

## Earlier status: quality validation and explicit dictionaries

The quality and dictionary-interface regressions pass **366 tests** using
`python3 -m pytest -q` (five PyMuPDF/SWIG deprecation warnings). No packages were
installed. `PROMPT.md` matches the three executable templates exactly.

`ExtractionResult` now subclasses `dict`: `result["input1"]` and
`result["input2"]` contain the assignment's element mappings; `result.to_dict()`
returns a detached built-in dictionary. Tests compare both mappings with the
reloaded YAMLs, including identical PDF inputs and failure cases. Metadata stays
in attributes. A shared converter prevents API/YAML schema divergence.

Complete source directives and every KDE association are validated before YAML
publication. The reported audit explanation, ownership fragments, mismatched
settings, and instruction sentences used as KDE names are rejected. Source
quotation catalogs help the real model copy complete wording. This conservative
policy is not a guarantee of semantic accuracy or recall. See
[the policy, API and verification details](QUALITY_VALIDATION.md).

The reviewer follow-up cases now preserve numeric/technical endings, accept
supported entity phrases such as `Audit logs`, and retain cross-page conditions
or reject uncertain tails. A generated two-page PDF regression exercises the
real PDF extractor. The updated real CPU smoke run completed all six calls on
ownership-control page excerpts from v0/v1. Both dictionaries matched YAML;
revalidation with the final policy retained the same complete 3.17 requirement.
Artifacts are in `.cache/verification/quality-dictionary-final/`. The quality
report distinguishes these from earlier rejected mount-point results.

The complete v0/v1 extraction remains outstanding. Historical model-run results
and chunk counts below predate the new prompts and quality policy.

## Historical status: execution fixes verified on real excerpts

The repetition, boundary, JSON-delimiter, cache-only loading and resume fixes
pass **302 tests** (`python3 -m pytest -q`), with five PyMuPDF/SWIG deprecation
warnings. No packages were installed during the fix. PROMPT.md matches the actual
three templates. The original failed-run TEXT log was preserved.

Real cached `google/gemma-3-1b-it` on CPU completed all 42 strategy/chunk
combinations for the formerly failed section (46 actual calls, including retries).
The production pipeline also processed actual single-page excerpts from both
PDFs using all three methods, producing two YAMLs and a complete seven-call log.
A real checkpoint-resume check reused those six successful responses without new
generation. Reviewed excerpt outputs are in
`.cache/verification/two-page-reviewed/`.

Full source coverage was checked using the actual tokenizer: v0 has 299 planned
chunks and v1 has 346, covering every extracted character. The complete v0/v1
model run has **not** been rerun successfully. Semantic quality remains limited:
source quotation matching cannot reject all audit descriptions or guarantee
correct KDE associations. Task 1's final full-document deliverables are therefore
still outstanding. See [the detailed fix and regression review](EXTRACTION_RUN_REVIEW.md).
Earlier statuses below are historical, not the current dependency/model status.

## Historical first full-document run: stopped before completion

The first real v0/v1 run loaded `google/gemma-3-1b-it` on MPS. The retained
`outputs/llm_outputs.txt` contains 100 actual invocations: 95 parseable responses
and five invalid responses. All are v0 zero-shot. Three malformed-JSON attempts
recovered on retry; both attempts on chunk 96 exhausted the 1,024-token output
limit. No YAML files were published. Few-shot, chain-of-thought, and v1 execution
were not reached. Actual checkpoint access and generation are now demonstrated,
but the full extraction and final deliverables remain incomplete.

A real cached-model rerun of chunk 96 with 4,096 output tokens also failed:
Gemma repeated the same two KDE entries and again hit the limit. Increasing the
limit alone is not a verified fix.

See [the extraction run review](EXTRACTION_RUN_REVIEW.md) for the complete audit,
including source-grounding counts and examples of incomplete or irrelevant
extractions. The 266 passing unit tests do not certify real model accuracy.
Earlier environment and test snapshots below are historical evidence, not the
current model-access status.

## Earlier successful verification after dependency installation

**All 266 tests pass. Real Gemma extraction and its final deliverables remain
outstanding.** This section supersedes the earlier blocked attempts below.

The user's installation log and local package metadata confirm these versions
in Homebrew Python 3.11.7: PyMuPDF 1.28.2, PyTorch 2.14.1, Transformers 4.57.6,
pytest 9.1.1, and PyYAML 6.0.1. Packages were installed by the user using
`python3 -m pip install -r requirements.txt`. They are in Homebrew's site-packages,
not `.venv`; shell activation did not persist across the separate command runs.
No additional packages were installed during this check.

The user ran `python3 -m pytest -q`: **266 passed, 5 warnings**, exit 0.
An independent check ran:

```bash
python3 -m pytest -q --junitxml=.pytest_cache/task1-final-verification.xml
```

It also returned **266 passed, 5 warnings**, exit 0. The warnings concern
PyMuPDF/SWIG type deprecations. The JUnit report now contains the successful full
suite, including 28 PDF tests and 15 CLI pipeline tests. All six required
functions now have passing tests. Inference remains mocked only in tests.

Additional direct checks:

- `validate_and_extract_pdfs([v0, v1])` succeeded on the provided files:
  v0 has 288 pages and 314,402 extracted characters; v1 has 293 pages and
  342,535 extracted characters.
- `validate_and_extract_pdfs([v0, v0])` succeeded and retained positions 1 and 2.
- Page-offset slices reconstruct the entire extracted text for each input.
- PROMPT.md exactly equals the document generated from the actual templates.
- The production `GemmaModel(ModelConfig(local_files_only=True)).load()` was
  invoked with downloads disabled. It imported the real installed frameworks
  and selected CPU, but stopped with an OSError because the requested checkpoint
  is not cached. This was not a model inference or a passing smoke test.
- `outputs/` contains only `.gitkeep`; no real YAML or TEXT output exists yet.

The earlier missing-dependency blockers are resolved for Homebrew Python.
The real-model steps still require model access, a successful checkpoint download,
a passing genuine smoke test, and full extraction. Account license approval,
authentication, real tokenizer coverage of these PDFs, and generated KDE accuracy
have not been verified. A successful PDF text extraction does not establish that
Gemma processed all source sections.

Remaining execution after accepting the model license and authenticating:

```bash
python3 -m src.task1 docker-cis-v0.pdf docker-cis-v1.pdf --output-dir outputs
```

Then inspect both actual YAML files and the complete invocation log, including
all three strategies on every chunk of both documents. Same-input naming,
non-overwrite behavior, YAML round trips, retries, deduplication and chunk coverage
logic are verified by passing tests; a real-model same-PDF run is still pending.

## Earlier verification attempts (historical)

Verification attempt: 2026-10-14. Scope: Task 1 only.

**Status: code and available unit tests verified; real extraction and final
deliverables remain blocked.** No real Gemma response was generated. This report
does not certify the project as ready for submission: the two model-derived YAML
files and full real-inference TEXT log are still missing.

## Environment and exact blockers

Checks used Python 3.11.7. The system interpreter has pytest and PyYAML but lacks
`pymupdf`, `torch`, `transformers`, and `huggingface_hub`. The project virtual
environment also lacks the required runtime dependencies.

An installation was attempted in the project virtual environment:

```bash
.venv/bin/python -m pip install --disable-pip-version-check --no-cache-dir \
  --index-url https://pypi.org/simple --retries 0 --timeout 10 -r requirements.txt
```

It exited with status 1:

```text
ERROR: Could not find a version that satisfies the requirement PyMuPDF<2,>=1.24.3 (from versions: none)
ERROR: No matching distribution found for PyMuPDF<2,>=1.24.3
```

Independent `socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)` checks for
both `pypi.org` and `huggingface.co` failed with:

```text
gaierror [Errno 8] nodename nor servname provided, or not known
```

The pip result does not establish that the dependency versions are unavailable;
the package service is unreachable from this execution environment. No packages
were installed by this attempt. Model access/license approval and hardware
compatibility remain unknown because the loader could not reach those stages.

## Tests actually executed

The unversioned Homebrew Python directory was added to this command's PATH so
the requested `python` command resolves to Python 3.11:

```bash
PATH="/opt/homebrew/opt/python@3.11/libexec/bin:$PATH" python -m pytest -q
```

Result: **exit 2, two collection errors**. Both `tests/test_pdf.py` and
`tests/test_cli_pipeline.py` fail to import `pymupdf`. The normal full suite did
not reach test execution. No missing dependency was replaced or hidden by a skip.

To execute all remaining tests:

```bash
PATH="/opt/homebrew/opt/python@3.11/libexec/bin:$PATH" python -m pytest -q \
  --continue-on-collection-errors --junitxml=.pytest_cache/task1-final-verification.xml
```

Result: **223 passed, 2 collection errors; exit 1**. There were no assertion
failures among the executed tests. The JUnit report is a local, ignored test
artifact, not a model execution log.

| Test module | Passing cases |
| --- | ---: |
| `tests/test_chunking.py` | 25 |
| `tests/test_cli.py` | 16 |
| `tests/test_consolidation.py` | 13 |
| `tests/test_extractor.py` | 34 |
| `tests/test_model.py` | 36 |
| `tests/test_outputs.py` | 26 |
| `tests/test_parsing.py` | 51 |
| `tests/test_prompts.py` | 22 |
| `tests/test_pdf.py` | Not collected: missing PyMuPDF |
| `tests/test_cli_pipeline.py` | Not collected: missing PyMuPDF |

`python3 -m compileall -q src tests` completed successfully, and
`python3 -m src.task1 --help` exited 0. CLI argument validation, module help with
dependencies blocked, and the actionable missing-dependency failure were also
exercised by the passing CLI tests.

## Six functions and prompt verification

AST inspection confirmed all six definitions and references in the indicated
tests. Passing tests establish behavior only within their tested boundaries.

| Required function | Source | Test evidence |
| --- | --- | --- |
| `validate_and_extract_pdfs` | `src/task1/pdf.py` | Tests exist in `test_pdf.py`; execution blocked |
| `build_zero_shot_prompt` | `src/task1/prompts.py` | Passing prompt tests |
| `build_few_shot_prompt` | `src/task1/prompts.py` | Passing prompt tests |
| `build_chain_of_thought_prompt` | `src/task1/prompts.py` | Passing prompt tests |
| `extract_kdes_with_gemma` | `src/task1/extractor.py` | Passing orchestration tests with framework/inference doubles |
| `write_llm_outputs_log` | `src/task1/outputs.py` | Passing logging tests with simulated records |

Direct assertions also verified:

- `PROMPT.md` equals `prompt_markdown()` exactly.
- Its only main sections are `## zero-shot`, `## few-shot`, and
  `## chain-of-thought`, in that order.
- Each builder called with literal `{document_name}` and `{document_text}`
  placeholders equals its entry in `TEMPLATES`.

Prompt tests checked the shared JSON schema, absence of zero-shot demonstrations,
two fictional few-shot examples, multiple KDEs, one-to-many associations, explicit
example exclusion, and staged analysis with final-only visible JSON.

## Actual input files

All three supplied files were opened as binary files, measured, hashed, and
checked for a `%PDF-` header. These checks establish presence and readability,
not full PDF integrity or extraction quality.

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| `docker-cis-v0.pdf` | 1757323 | `bb2b41d713c07d7886e6644158d1c92b90ab1c34a642d4596c7d8c064975f54b` |
| `docker-cis-v1.pdf` | 1924999 | `050e076415f7e2a81c48853f26f42fd24eab0dd40fe1a756f5e7e8639d09ee24` |
| `docker-cis-v2.pdf` | 2554195 | `a4a7cb300bec013db6ad8e3578d8709bda99748616b497c806523d8d7edccb07` |

## Genuine model smoke-test attempt

The production `GemmaModel` was invoked directly without mocks, using the fixed
checkpoint `google/gemma-3-1b-it`, `max_input_tokens=4096`, and
`max_new_tokens=512`. The intended input was a small, explicitly synthetic text:

```text
1.1 Restrict access to the Docker daemon socket.
1.2 Audit access to the Docker daemon socket.
```

The smoke sequence built a zero-shot prompt, called `runner.load()`, and was
prepared to call `runner.generate(prompt)` and `parse_model_response(...)`,
reject token-limit termination, require nonempty KDEs, and check returned
requirements against that source. It stopped at `runner.load()` with exit 1:

```text
SMOKE BLOCKED: Gemma dependencies are missing or incompatible. Activate your project virtual environment and run: python -m pip install -r requirements.txt (requires PyTorch and transformers >=4.50).
CAUSE: ModuleNotFoundError No module named 'torch'
```

No weights were loaded or downloaded, no generation call completed, and no
response was available to parse. This is a blocked smoke attempt, not a passing
smoke test or a model JSON failure. Following the requested gate, the full v0/v1
extraction was not started after this failure.

## Output, log, and coverage checks

The `outputs/` inventory contains only `.gitkeep`. Consequently there are no
real YAML files to load, KDEs to check against the CIS documents, or real TEXT
records from which to confirm prompt execution. Those acceptance checks remain
outstanding.

The passing tests did exercise the following with controlled in-memory documents
and temporary files:

- YAML `safe_dump`/`safe_load` round trips, exact sequential `elementN` keys,
  `name`/`requirements` fields, UTF-8 strings, and no extra metadata.
- Conservative normalized KDE merging, duplicate removal, multiple requirements,
  deterministic ordering, source quotation checks, and exclusion of unsupported
  or fictional requirements.
- Separate positional filenames for identical input documents/stems, preserving
  both outputs, and refusing existing targets before model loading.
- All three methods on both documents and every planned chunk, one model load,
  original/retry record retention, exact prompts/raw responses, and all required
  TEXT labels. These records came from test doubles, not Gemma.
- Exact reconstruction of source text from chunk offsets with/without overlap,
  Unicode and page coverage, instruction/retry overhead, output budget reserves,
  and explicit errors when content cannot fit. Token counts in these tests use a
  byte-tokenizer double.

This verifies coverage logic under tests. It does **not** establish that every
section of the actual CIS PDFs was extracted, tokenized, or processed by Gemma.
That requires a successful production run and inspection of its chunk/record
metadata. Text coverage alone also cannot prove that an LLM recalled every KDE.

## Task 1 rubric audit

The assignment in `docs/ASSIGNMENT.md` gives Task 1 a 40% weight and lists the six
functions, prompts, two YAML deliverables, and tests; it does not give finer point
allocations. The table also covers the explicit Task 1 requirements in this
conversation. “Unit verified” does not imply real-model verification.

| Requirement | Evidence and remaining work |
| --- | --- |
| Exactly two inputs; arbitrary versions and same PDF twice | CLI count checks pass; positional extraction/output tests pass. Actual PDF parsing is blocked. |
| Existence, extension, readability, integrity, encryption and empty-text checks | Implemented and PDF test cases present; PDF test execution is blocked. |
| Every page and useful source structure retained | Implemented with page offsets/markers; not verified on actual files. |
| All six required functions | Definitions and tests confirmed; five functions have executed tests, PDF function tests blocked. |
| Three distinct prompt strategies and same JSON schema | Unit verified. |
| Exactly three synchronized PROMPT.md sections | Direct equality assertions and unit tests pass. |
| Actual instruction checkpoint, transformers/PyTorch, chat template | Production code inspected; wrapper contract tests pass. Actual loading blocked. |
| One model instance, inference/eval mode, deterministic decoding, new-token decoding | Unit verified with framework doubles. Hardware execution unverified. |
| CPU/CUDA/MPS, configurable budgets/cache, actionable access errors | Unit verified with doubles and CLI parser tests; actual hardware/access unverified. |
| Token-aware chunks, overlap, metadata, output reserve, no silent truncation | Unit verified with tokenizer double; actual PDF/model coverage unverified. |
| Every strategy on every chunk of both inputs | Unit verified; no real execution records available. |
| Strict JSON/schema checks, safe fence recovery, one real-model retry path | Parser and orchestration unit tests pass; real Gemma behavior unverified. |
| Grounding, deterministic consolidation, distinct concepts and multiple requirements | Unit verified; semantic correctness/recall on actual CIS data unverified. |
| Two source-specific YAML files with elementN/name/requirements | Format and round-trip tests pass. Required real output files are missing. |
| Same-name outputs do not overwrite each other | Unit verified, including same `Document` twice and duplicate stems. Actual same-PDF CLI test blocked. |
| Complete TEXT log of prompts, responses, methods, chunks and retries | Unit verified. Required real execution log is missing. |
| Connected CLI, paths/statistics, settings, nonzero errors | Argument/help tests pass; full PDF-to-output CLI tests blocked. |
| Offline tests and one passing test per required function | 223 available tests pass without model downloads. PDF function's passing-test requirement remains unmet here. |
| Dependencies, README, authentication/setup instructions | Present and reviewed; clean-environment installation failed due to connectivity. |
| Production inference without fake output, no hardcoded KDEs or other LLM | Production code inspected; simulated responses are confined to tests. No real output is claimed. |
| Final actual-document relevance, duplicate/fabrication inspection | Not performed: no generated deliverables. |

## Remaining work before final acceptance

1. Install the declared dependencies in an environment that can reach PyPI.
2. Run `python -m pytest -q` successfully, including the PDF and CLI pipeline tests;
   fix any failures that become visible once those modules can load.
3. Obtain/confirm license-approved Hugging Face access and run the genuine smoke
   test successfully. Neither account access nor available device memory has been
   established by this blocked attempt.
4. Run the requested pair from `Task-1-Extractor/`:

   ```bash
   python -m src.task1 docker-cis-v0.pdf docker-cis-v1.pdf --output-dir outputs
   ```

5. Inspect both YAML files against the actual source text, reload them with
   `yaml.safe_load`, check normalized duplicates and unsupported requirements,
   and inspect the full log for each document/strategy/chunk and retry.
6. Verify actual tokenizer chunk offsets cover the complete extracted documents
   and each planned chunk has all three completed strategies. Run an identical
   PDF pair in a separate output directory and verify the two distinct files.

## Follow-up review and fixes

The follow-up review reproduced two defects with failing regression tests, then
fixed them in `src/task1/parsing.py` and `src/task1/extractor.py`:

- JSON containing an integer above Python's digit conversion limit raised plain
  `ValueError`, bypassing the bounded retry and leaving its log status pending.
  It now raises `ResponseValidationError`, preserves the raw response, and
  follows the existing one-retry path.
- Interrupting generation left a saved invocation with status `pending`. It now
  records `interrupted` and an explanatory error before propagating the interrupt;
  it does not fabricate a response or publish YAML.

The two regression tests in `tests/test_extractor.py` failed before the fixes.
Afterward, the focused extractor/parser suite passed all 85 tests, and the full
collectable suite passed 223 tests with the same two missing-PyMuPDF collection
errors. The JUnit report was refreshed. No assertion failures remain among the
executed tests; the two PDF-dependent modules remain unverified.

The actual CLI command for v0/v1 was retried and exited 1 with the actionable
missing-`pymupdf` dependency message before PDF extraction. A direct production
`GemmaModel.generate` smoke attempt with one short synthetic requirement also
exited 1 during lazy loading because `torch` is missing. Installation and DNS
checks reproduced the same environment blockers. No generation occurred.

The review updated this report, the README, extraction-status documentation, the
two source modules, and the regression tests. No prompt templates or Tasks 2–4
were changed, and no model-derived output was created.
