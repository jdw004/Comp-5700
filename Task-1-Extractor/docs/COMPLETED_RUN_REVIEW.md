# Task 1 completed-run review

The complete v0/v1 extraction finished on October 21, 2026, using
`google/gemma-3-1b-it`, Python 3.12.14, PyTorch 2.10.0+cu128, Transformers
4.57.6, and an NVIDIA GeForce RTX 3070. All 299 v0 chunks and 346 v1 chunks
completed zero-shot, few-shot, and chain-of-thought processing: 1,935 planned
combinations, 1,955 actual invocations, 17 retry calls, and 18 rejected attempts.
The final invocation is timestamped 8:06:57 PM Central. The original raw TEXT log
is preserved byte for byte in `submission/v0-v1/llm_outputs.txt`.

The run stopped once on v1 few-shot chunk 18. Its approximately 256-token-or-less
source fell below the original fallback threshold. Lowering that threshold to
128 tokens allowed three smaller pieces to complete. The existing depth limit,
bounded retries, source coverage checks, and checkpoint records were preserved.
Resume reused successful calls; no failed response was promoted to success.

## Reviewed artifacts and provenance

The original policy-6 consolidation produced 150 KDEs / 188 associations for v0
and 160 KDEs / 210 associations for v1. Replaying the same real responses with
review policy 7 removes two names per document: an instruction lead-in in both,
`Ensure` in v0, and a `chmod` invocation in v1. No replacement names or
requirements were invented. The reviewed YAMLs contain:

| Input | Pages | KDEs | Requirement associations | Distinct requirement strings | Assessed titles represented |
| --- | ---: | ---: | ---: | ---: | ---: |
| docker-cis-v0.pdf | 288 | 148 | 186 | 117 | 104 / 117 |
| docker-cis-v1.pdf | 293 | 158 | 207 | 133 | 111 / 117 |

The `Add the line below ...:` name escaped the old check because a colon-ended
instruction lead-in is deliberately not a complete actionable requirement.
Name validation now rejects explicit instruction verbs even in incomplete
lead-ins, while preserving noun phrases such as `Audit logs` and standalone
Dockerfile instruction names such as `COPY` and `ADD`. Full `chmod`, `chown`,
and `chgrp` invocations are rejected as entity names.

`scripts/review_run.py` verifies every checkpoint record against its exact TEXT
log block, checks the prompts against PROMPT.md's executable templates, verifies
prompt source against the supplied PDFs, checks all chunk/strategy combinations,
and checks complete source coverage of the recovered split parent. It parses
only successful responses, applies consolidation, verifies every retained
association against the full source, and validates/reloads the exported YAMLs.
It never loads a model. Reproduce with a fresh output directory:

```powershell
..\.venv\Scripts\python.exe scripts/review_run.py docker-cis-v0.pdf docker-cis-v1.pdf --run-dir outputs/windows-gpu-v0-v1 --output-dir submission/review-copy
```

The inference checkpoint is retained locally and ignored by Git. Its hash and
fingerprint are in `submission/v0-v1/review.json`; the raw TEXT log and reviewed
YAMLs are committed. Policy 7 intentionally changes future resume fingerprints.
Replaying policy-6 evidence for review is explicit postprocessing, not a claim
that the original inference used policy 7.

## Quality findings and limits

Every accepted association passed the source quotation and local entity checks.
A review of the exported names identified and removed the obvious instruction
and shell-command names above. Spot checks include `/etc/docker directory`
ownership/permissions, `COPY`/`ADD` Dockerfile guidance, and `AppArmor Profile`.
Names such as `Docker daemon`, `Non-Root Docker Daemon`, and other spelling
variants may remain separate because synonym merging is intentionally limited.
This review is not an exhaustive human semantic audit of every association.

Assessed-title coverage is a narrow automatic diagnostic, not semantic recall:
a missing title may have a related remediation requirement in the YAML, and a
present title does not prove perfect KDE selection. The review lists all 13 v0
and six v1 unrepresented titles in `review.json`. Examples include the default
bridge traffic recommendation and several file-auditing recommendations.
Both PDFs were processed in full, but the small model and conservative validator
still omit information. Do not report these YAMLs as a complete ground truth or
interpret model omissions as real differences in Task 2 without review.

Rejection warnings count candidate associations across repeated chunks and
prompt strategies, not unique source controls. Filtering protects against bad
results but is not evidence of completeness. Windows symlink-cache warnings,
`torch_dtype` deprecation, and ignored greedy-decoding `top_k` flags did not
prevent the completed inference. Model log/checkpoint data remain unchanged.

## Tests and Task 1 deliverable check

The full Windows suite passes **492 tests with no skips or exclusions**:

```powershell
..\.venv\Scripts\python.exe -m pytest -q
```

The sandbox verification used an explicit writable `--basetemp` directory and
`-p no:cacheprovider`; these only control test temporary files/cache. Two original
Windows failures were resolved: output preparation explicitly rejects overlong
Windows filename components before model loading, and the unreadable-permission
metadata test simulates POSIX read bits instead of assuming Windows `chmod(0)`
removes read access. A separate test still checks file-open PermissionError.
Regression tests cover the small-source recovery and invalid names found here.

| Task 1 requirement | Evidence |
| --- | --- |
| Two validated PDFs | `src/task1/pdf.py`, real PDF tests, full v0/v1 run |
| Three prompt-building functions | `src/task1/prompts.py`; exact templates in `PROMPT.md` |
| Required Gemma checkpoint; all prompt methods | 1,955 unchanged logged invocations; complete combination audit |
| Nested dictionary and two named YAML outputs | `src/task1/extractor.py`; schema/round-trip tests; `submission/v0-v1/*.yaml` |
| TEXT model name/prompt/type/output log | `src/task1/outputs.py`; log tests; `submission/v0-v1/llm_outputs.txt` |
| Six functions with test cases | Implementation/test mapping in Task 1 README; 492 passing tests |

This completes the requested Task 1 deliverable package, subject to the stated
extraction-quality limitations. Tasks 2–4 are separate remaining project work.
