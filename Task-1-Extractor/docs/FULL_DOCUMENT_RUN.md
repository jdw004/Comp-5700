# Complete v0/v1 extraction run

Current Task 1 status: the completed Windows GPU run, policy-7 reviewed YAMLs,
492 passing tests, and known omissions are documented in
[COMPLETED_RUN_REVIEW.md](COMPLETED_RUN_REVIEW.md). The development-run evidence
below is historical and retains its original results.

This records actual full-document execution attempts. Page-excerpt checks are
separate evidence and do not satisfy the final-output requirement.

All commands in this document now run from `Task-1-Extractor/`. During the
repository reorganization, the current submission checkpoint was verified against
the original PDFs, prompts, settings and chunk plan, then its fingerprint was
updated solely for the relocated PDF paths. All 12 invocation records and the
TEXT log were preserved byte for byte. The original checkpoint and relocation
manifest are backed up in the ignored `.cache/verification/` directory. The new
fingerprint and log were checked again using the moved inputs and actual cached
tokenizer; no model inference was performed for this directory move.

## First current-policy attempt: stopped, no final outputs

Command executed using the existing installation and cached checkpoint:

```bash
OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 python3 -u -m src.task1 \
  docker-cis-v0.pdf docker-cis-v1.pdf \
  --output-dir outputs/final-v0-v1 --local-files-only
```

Both complete PDFs validated (288 and 293 pages). The real model loaded on CPU;
CUDA and MPS were unavailable to this process. Planning produced 299 and 346
chunks, requiring 1,935 successful strategy/chunk combinations.

The command exited 1 at v0 zero-shot chunk 25. The first response was malformed
JSON; its bounded retry returned an array of strings instead of objects with
`name` and `requirements`. There are 26 real invocation records: 24 successful
combinations and two invalid attempts. No YAML files were written. The complete
failure evidence remains in `outputs/final-v0-v1/llm_outputs.txt`,
`task1-checkpoint.jsonl`, and `console.log`.

## Schema correction

The actual response schema now follows the source quotation catalog, rather than
preceding the source text. It explicitly distinguishes an array of KDE objects
from the catalog's array of quotation strings. The bounded retry repeats that
object schema and requires both fields. `PROMPT.md` was regenerated from the
templates, including the exact retry suffix inside all three sections.

The complete offline suite passes **420 tests**, with five PyMuPDF/SWIG
deprecation warnings (`python3 -m pytest -q --tb=short`). Tests specifically cover
schema placement and the corrective retry contract. No packages were installed.

The exact failed source chunk passed real cached Gemma inference with all three
strategies: three actual calls, no retries. Its raw responses and validation
record are kept separately under `.cache/verification/full-run-schema-smoke/`.

## Fresh run with corrected schema prompts: stopped at chunk 73

```bash
OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 python3 -u -m src.task1 \
  docker-cis-v0.pdf docker-cis-v1.pdf \
  --output-dir outputs/final-v0-v1-schema --local-files-only
```

This run did not reuse the previous attempt's responses. It passed the earlier
failure at chunk 25 and completed 72 v0 zero-shot chunks. Chunk 68 recovered from
a repetition stop on its one retry. Both attempts on chunk 73 omitted a required
`requirements` field, so the command exited 1. Its 75 actual calls (72 successful,
three invalid) remain in `outputs/final-v0-v1-schema/`. No YAMLs were published.

## Structural decoding correction

`src/task1/json_decoding.py` now constrains generated tokens to the assignment's
JSON structure. Gemma chooses every name and requirement value; the code only
masks syntax/schema violations, with no hardcoded security concepts or substitute
results. EOS is allowed only after the root object closes. Length/repetition
failures still require the existing bounded real-model retry.

The full offline suite passes **458 tests**, with five PyMuPDF/SWIG warnings.
Both failed chunks (25 and 73) passed all three strategies using real Gemma:
six actual calls, no retries. Evidence is in
`.cache/verification/full-run-json-constraints/`. This checks schema reliability
on those observed failures, not complete extraction recall.

## Fresh run with structural decoding: stopped during few-shot

```bash
OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 python3 -u -m src.task1 \
  docker-cis-v0.pdf docker-cis-v1.pdf \
  --output-dir outputs/final-v0-v1-json --local-files-only
```

This used `constrain_json=True` and the existing 1.05 repetition penalty. No
responses from either older run were reused. All 299 v0 zero-shot chunks finished.
The first 64 v0 few-shot chunks also finished; chunk 39 required one retry after
repeated entries exhausted its output budget. Both attempts on few-shot chunk 65
failed: the first exhausted 1,024 output tokens and the retry stopped for a token
loop. Neither response established a complete extraction, so the command exited 1.

There are **366 actual invocation records, 363 successful combinations, three
invalid responses, and two retries**. No YAMLs were published. The original log,
checkpoint and console output remain in `outputs/final-v0-v1-json/`. The raw
failures show repeated entries and whitespace, so simply raising the output limit
would not address the observed problem. Separate real-Gemma tests at repetition
penalties 1.10 and 1.20 both failed the same chunk after their bounded retry.
Their actual logs remain under `.cache/verification/full-run-repetition-110/` and
`full-run-repetition-120/`. Neither setting was adopted as a production default.

At the user's request, a real-model comparison of 900/4, 1,800/8, and 3,600/16
source-token/recommendation limits finished on identical ordinary and dense
source sections. The benchmark records runtime, successful calls, retries,
accepted associations, rejected associations, and source-directive omissions.
Its evidence is under `.cache/verification/chunk-benchmark-v1/`. These are
diagnostic excerpts, not final full-document outputs. No new full run is active.
See [the measured results](CHUNK_BENCHMARK.md): larger chunks reduced dense-case
runtime but lost substantial requirement coverage, so no larger configuration
has been adopted.

## Decoder progress regression: valid JSON, quality still insufficient

Decoder version 2 excludes whitespace-only tokens outside JSON string values.
The real cached model was tested on v0 few-shot chunks 65 and 39 with the original
900/4 chunk limits, 1,024 output-token budget, and 1.05 repetition penalty:

```bash
OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 PYTHONPATH=. python3 -u \
  .cache/verification/decoding_v2_smoke.py 1.05 \
  .cache/verification/full-run-decoding-v2
```

Both returned schema-valid JSON ending with EOS on their first attempts. Two
actual calls and no retries are recorded in that directory. This resolves the
observed generation failure on these two cases, not all possible failures.
Full-source policy-6 validation accepted **0 of 6** raw associations from chunk
65 and **4 of 9** from chunk 39. The rejected results include instruction-like
KDE names and unsupported or incomplete quotations. `quality-review.json`
records those decisions separately from `validation.json` and the original log.
Thus schema progress is not sufficient evidence to restart an hours-long run
and call its results accurate. No final full-document YAMLs were produced.

## Final verification procedure

A fresh submission run was started after the user clarified that completing the
assignment takes priority over additional accuracy experiments. It uses the
existing pipeline, with the following settings to reduce model calls:

```bash
OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 python3 -u -m src.task1 \
  docker-cis-v0.pdf docker-cis-v1.pdf --output-dir outputs/submission-v0-v1 \
  --local-files-only --chunk-size-tokens 3600 \
  --max-recommendations-per-chunk 16 --max-input-tokens 12288 --max-new-tokens 3072
```

Planning produced 58 chunks for v0 and 66 for v1: 372 required combinations
across all three prompts. Completion must be established from the exit status,
both YAML files and the complete invocation records. The separate experimental
source-constrained decoder was archived under `.cache/verification/` and is not
part of this run or the production application. No new packages were installed.

The CPU process was stopped with SIGINT (exit 130) after the user confirmed that
MPS is available in their terminal. One invocation completed; the next is logged
as interrupted. The checkpoint and TEXT log were verified consistent. The user
can run the same command with `--resume` in that terminal. Keep `--device auto`
(the original setting), which selects MPS there; explicitly changing the device
setting would invalidate the checkpoint fingerprint. Final YAMLs are still pending.

The user's subsequent MPS run failed on v0 zero-shot chunk 2: 3,072 output tokens
on its first attempt and a repetition stop on its retry. Recovery now subdivides
only failed large chunks, preserving all text and the original raw records.
The exact failed chunk was recovered with the real cached model on CPU as eight
smaller pieces: **eight successful calls, zero retries**. Character offsets
reconstructed its complete original text. Results were appended to the existing
submission checkpoint and TEXT log, which were verified consistent; no failure
record was edited or replaced. Evidence is in
`.cache/verification/adaptive-recovery-result.json` and the submission log.

The same original CLI command with `--resume` can now continue on the user's MPS
device. The prompts, model settings, initial plan and accuracy policy are
unchanged. Both the original successful call and all eight successful children
will be reused. This is recovery of the failed section, not completion of the
full two-document extraction. All 485 unit tests pass.

`.cache/verification/full_run_verify.py` checks that each planned combination has
a successful real response, verifies each exact TEXT execution record, validates
both YAML schemas, and reconstructs complete source text from chunk offsets.
It replays only the completed checkpoint into a separate verification directory
to obtain the actual returned dictionaries and compare them with the original
YAMLs. The replay must add zero generation calls, and the original files' hashes
must remain unchanged. Only after every assertion passes does it write
`verification.json` and `returned-dictionaries.json` alongside the final outputs.

Completing these execution checks is distinct from assessing extraction recall
and semantic accuracy, as described in [the accuracy review](ACCURACY_REVIEW.md).
