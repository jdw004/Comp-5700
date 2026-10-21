# Review of the first real Gemma extraction

Reviewed on 2026-10-15 using the actual retained `outputs/llm_outputs.txt`.
The original log was preserved unchanged (1,032,922 bytes). This is a partial
execution review, not a successful final extraction report.

## Execution evidence

The user ran:

```bash
python3 -m src.task1 docker-cis-v0.pdf docker-cis-v1.pdf --output-dir outputs
```

The command loaded `google/gemma-3-1b-it` on MPS in float32 and planned 108 chunks
for v0 and 117 for v1. The retained log has 100 actual model responses. All are
for v0 with the zero-shot prompt. Of these, 95 have status `valid-recovered`
(Markdown JSON fences removed), and five have status `invalid`.

| Document | Prompt type | Completed chunks |
| --- | --- | ---: |
| v0 | zero-shot | 95 / 108 |
| v0 | few-shot | 0 / 108 |
| v0 | chain-of-thought | 0 / 108 |
| v1 | zero-shot | 0 / 117 |
| v1 | few-shot | 0 / 117 |
| v1 | chain-of-thought | 0 / 117 |

The first attempts for chunks 64, 81, and 88 returned malformed JSON; the bounded
retry recovered each one. Both attempts for chunk 96 reached 1,024 generated
tokens and stopped midway through a JSON string. The failed chunk is a dense
recommendation checklist. The focused follow-up below shows that repetitive
generation, rather than just a long distinct result, is exhausting the limit.

This was a generated-response limit, not input-context truncation or a PDF read
failure. The extractor correctly refused the incomplete response and exited 1.
It had completed only 95 of the 675 planned document/strategy/chunk combinations.
The later chunks and other strategies were not processed after the explicit
failure. No YAML files were published; the original TEXT log remains available.

## Quality findings

A review of the 95 parseable responses found 299 KDE occurrences with 372
requirement associations before consolidation. Applying the existing source
quotation checks and deterministic merger to these *partial* responses produced
90 names and 236 associations. This was an in-memory audit only; these values
were not saved as final YAML outputs.

The source filter excluded 104 invalid/unsupported requirement associations and
78 KDE occurrences with no remaining supported requirements. Source quotation
matching is only a textual check; it does not prove that the item is a meaningful
security requirement or that the KDE classification is correct.

Concrete problems remain in the raw model output:

- Introductory descriptions and glossary labels such as `Assessment Status`
  were classified as KDEs with descriptive prose as requirements.
- Some checklist responses copy checkbox glyphs and stop at a line break,
  dropping values or the remainder of the requirement.
- Only 23 of the 372 raw requirement associations begin with a dotted numeric
  identifier. This count alone is not a completeness metric, but manual samples
  also show identifiers being omitted.
- All 95 successful responses required fence removal despite the prompt's
  JSON-only instruction; the parser handled these without changing the content.

A larger generation budget was tested below and did not resolve the cutoff.
It also does not fix these extraction-quality issues or establish Task 1 success.
The full run must still complete all three methods for both PDFs and produce
reviewable YAML files before the final deliverables can be accepted.

## Focused follow-up

The exact original chunk 96 zero-shot prompt was rerun through the real cached
`google/gemma-3-1b-it` checkpoint with `max_new_tokens=4096`, greedy decoding,
float32, and CPU. This session does not expose MPS. No packages were installed,
and the full document run was not restarted.

Result: **still invalid, stopped at 4,096 generated tokens** after approximately
375 seconds. A scan of complete `name` fields in the unfinished response found
69 entry starts but only 9 distinct name strings. The `/etc/sysconfig/docker`
ownership entry appeared 31 times and its permissions entry 29 times. This
confirms a repetitive generation failure; merely raising the response limit is
not a verified remedy. The response remains incomplete JSON and was not used to
produce YAML.

The exact prompt and raw response are retained separately in
`.cache/verification/chunk96-4096-local.txt`. The original `outputs/llm_outputs.txt`
was not modified. This isolated call does not count as completing chunk 96 or the
full extraction.

An initial cache-only attempt through the production wrapper failed before model
generation because the installed Transformers tokenizer still attempted a remote
metadata request. The successful focused setup resolved the same requested model
ID to its cached snapshot using `snapshot_download(..., local_files_only=True)`
and loaded AutoTokenizer/AutoModelForCausalLM directly from that local snapshot.
The generation result above is real Gemma output; the earlier setup-failure
artifact is diagnostic only.

The follow-up fixes address repeated output and dense checklist chunks, and
strengthen instructions distinguishing requirements from descriptive text. The
original outputs above remain unchanged evidence of the initial failure.


## Fixes implemented on 2026-10-15/16

- Clean empty checkbox glyphs while preserving technical text.
- Cap dense checklist chunks at four numbered recommendations by default.
- Align overlap to headings, paragraphs, lines or words instead of beginning
  inside tokens such as `(Manual)`; retain complete source-character coverage.
- Use a mild repetition penalty and stop exact token loops. Truncated or
  repetition-stopped output is rejected and receives the bounded model retry.
- Recover missing closing JSON delimiters only when quoted values are complete;
  retain original responses and validate both strict JSON and the exact schema.
  This inserts no KDEs, names, requirement strings or identifiers.
- Resolve cache-only model loading to a local Hugging Face snapshot, avoiding
  the unexpected tokenizer metadata network request.
- Persist checkpoints and provide `--resume`. Completed calls are reused only
  with matching source text, chunk plans, prompts, settings and TEXT records.
  The original failed run cannot be resumed because it predates these
  checkpoints and used different prompts; use a new output directory.

`python3 -m pytest -q --junitxml=.pytest_cache/task1-fixed-verification.xml`
passed **302 tests**, with five PyMuPDF/SWIG deprecation warnings. The suite
includes all six functions plus new repetition, bracket-recovery, source coverage,
cache-only loading, checkpoint validation and interrupted-CLI resume tests.
PROMPT.md exactly matches the three executable templates. No packages were
installed during these fixes.

Using the actual cached tokenizer, the updated default plan covers every
extracted character of v0 (288 pages, 299 chunks) and v1 (293 pages, 346 chunks).
The coverage audit is `.cache/verification/fixed-coverage.json`. This proves
chunk coverage, not model recall. All three methods on both complete documents
would require 1,935 initial calls, plus any retries.


### Genuine failed-section regression

The original failed section was split into 14 boundary-aligned chunks and run
with all three prompt strategies using the cached real Gemma checkpoint on CPU.
All **42** chunk/strategy combinations now have parseable responses after the
bounded retries and documented delimiter recovery. The two raw logs contain
**46 actual calls**:

- `.cache/verification/aligned-section.txt`
- `.cache/verification/aligned-section-continuation.txt`

The continuation reused already generated responses after validating them with
the current parser; it did not fabricate or duplicate invocations. The raw logs,
including their original validation statuses, were preserved. The current-parser
audit is `.cache/verification/fixed-section-audit.json` and can be repeated with
`PYTHONPATH=. python3 .cache/verification/audit_fixed_section.py`.

The audited chunk text was verified against the actual provided v0 PDF. Its
source-supported consolidation contains 59 normalized KDE names and 108
requirement associations. It excludes 33 unsupported associations and 26 empty
KDE occurrences. Of 34 numbered source identifiers, 28 occur in retained
quotations. That identifier count is not a recall score: some returned quotations
omit IDs or contain only fragments. Semantic association quality and completeness
still need review; valid JSON and literal source matching do not establish them.


### Real pipeline and resume checks

The production pipeline was run on actual PDF excerpts copied with PyMuPDF:
v0 page 13 and v1 page 16. Both excerpt files passed normal PDF validation.
Gemma ran all three methods on both inputs: seven calls, including one successful
few-shot retry. Both YAML files round-tripped through `yaml.safe_load`, and the
TEXT log and JSONL checkpoint contained the actual invocations.

Manual inspection found a schema-placeholder name `KDE`; consolidation now
excludes that placeholder and related schema labels without guessing a new name.
A real resume check copied the genuine checkpoint/log into a fresh verification
directory, reused all six successful responses, and regenerated the two YAMLs
without any new model calls. The copied TEXT log remained byte-identical.
Reviewed artifacts are:

- `.cache/verification/two-page-reviewed/docker-cis-v0-page13-kdes.yaml`
- `.cache/verification/two-page-reviewed/docker-cis-v1-page16-kdes.yaml`
- `.cache/verification/two-page-reviewed/llm_outputs.txt`
- `.cache/verification/two-page-reviewed/task1-checkpoint.jsonl`

Each reviewed YAML contains three KDEs. These are page-excerpt outputs only.
An audit explanation (`This should return whether the configured root directory
is a mount point.`) was still classified as a requirement. It is a literal source
quote, so the textual grounding check cannot establish its semantic role.
Synonymous concepts also remain separate under conservative name matching.
The complete v0/v1 extraction and semantic acceptance review remain unfinished;
no complete-benchmark YAML outputs are claimed.
