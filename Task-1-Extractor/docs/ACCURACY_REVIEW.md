# Task 1 accuracy and omissions review

Current Task 1 status: the completed Windows GPU run, policy-7 reviewed YAMLs,
492 passing tests, and known omissions are documented in
[COMPLETED_RUN_REVIEW.md](COMPLETED_RUN_REVIEW.md). The development-run evidence
below is historical and retains its original results.

## Scope and evidence

This review uses the original Task 1 requirements, both complete supplied PDFs,
and the available actual Gemma responses. There is no completed full v0/v1 YAML
pair to certify. The original `outputs/llm_outputs.txt` stopped during v0
zero-shot; later YAML files are page excerpts. Their historical contents were
preserved. No dependencies were installed during this review.

The reproducible audit and its before/after evidence are in
`.cache/verification/accuracy-review/`:

- `audit.py`, `before.json`, `after.json`, `after.txt`: each parsed association,
  source file fingerprint, acceptance decision, and complete-source inventory.
- `check_coverage.py`, `coverage.json`: actual cached Gemma tokenizer checks on
  both complete PDFs, without model generation.
- `reviewed-yaml-decisions.json`: revalidation of the originally reported
  page-13/page-16 YAMLs. Their audit explanations remain rejected; their other
  associations lack the required local evidence. Original files were preserved.
- `smoke.py`, `inputs/`, `gemma/`, `gemma-final/`, `gemma-prompt-review/`:
  actual source-page inputs, real Gemma calls and excerpt outputs. These are not
  full-document results. Earlier runs preserve evidence of defects found during
  review; these templates predate the subsequent full-run schema correction.

The historical replay covers these real execution logs:

| Log | Actual calls | Schema-valid responses |
| --- | ---: | ---: |
| `outputs/llm_outputs.txt` | 100 | 95 |
| `.cache/verification/aligned-section.txt` | 18 | 16 |
| `.cache/verification/aligned-section-continuation.txt` | 28 | 25 |
| Total | 146 | 136 |

All 527 requirement/KDE associations from those 136 responses were checked
against their complete source document. Invalid attempts remain in their logs;
no output was invented to replace them. Replaying responses through a validator
does not invoke Gemma or measure the revised prompts' recall.

## Fixes and regression evidence

`src/task1/quality.py` now accepts explicit controls in Description sections,
while retaining the exclusion of explanatory audit prose. Previously it dropped
real controls such as “Audit all Docker daemon activities.” and “Set Docker
daemon log level to info.” Mixed paragraphs retain only complete directives,
except when a qualification requires keeping the whole scope together.

Local evidence checks now handle scanned/scanning, rebuilt/rebuilding,
bound/binding, auditing/audit, autolock/auto-lock, readonly/read only, and
rootfs/root filesystem. Resource words must still match. An explicit prohibition
on exposing a resource supports access to that resource, without equating access
with ownership or permissions. Technical path matching accepts sentence-final
punctuation but rejects different filenames and case mismatches.

Five actual model associations rejected by the previous policy now pass:

| Model KDE name | Complete source recommendation restored/retained |
| --- | --- |
| `ReadonlyRootfs` | 5.13: container root filesystem mounted read only |
| `Device Access` | 5.18: host devices not directly exposed to containers |
| `Swarm Autolock` | 7.5: swarm manager run in auto-lock mode |
| `image scanning and rebuilding` | 4.4: images scanned and rebuilt with security patches |
| `Incoming container traffic binding` | 5.14: incoming traffic bound to a specific host interface |

The table abbreviates titles for readability; the audited data retains complete
source wording and identifiers. The code contains no document-specific KDE list.

Four previously accepted names are now rejected as instruction clauses:
“setuid and setgid permissions are removed”, “COPY is used instead of ADD in
Dockerfiles”, “secrets are not stored in Dockerfiles”, and “only verified packages
are installed”. No replacement names are guessed. Paths containing words such
as `is` and valid noun phrases such as `Audit logs` remain supported.

Complete command/configuration values are retained across blank lines. A lead-in
such as “You should execute the command below.” cannot stand alone merely because
it ends with a period. Sequenced instructions such as “Then, restart…” retain
the command. Complete unconditional remediation examples can be quoted separately;
an earlier “If the file exists” or later exception cannot be dropped. The new
real smoke test exposed the unconditional-example and sequenced-command omissions;
failing tests reproduced both before the fixes.

`src/task1/consolidation.py` now merges prose forms such as
`host_network_namespace` and `host's network namespace`. This fixes a duplicate
observed in actual responses. Paths, flags and backtick-quoted identifiers retain
their spelling; other synonyms or merely related concepts are not guessed.
Regression tests check deterministic ordering and protected technical identifiers.

The real excerpt runs also exposed schema placeholders used as KDE names and
otherwise eligible directives left without valid associations. All three prompt
templates now end with explicit noun-phrase naming instructions, a prohibition on
schema-placeholder names, and a check of every listed directive for a supported
association. `PROMPT.md` was regenerated from those actual templates and retains
the exact retry suffix inside each of its three sections. This requests coverage;
it does not guarantee that a 1B model complies.

In the historical replay, accepted association occurrences change from 37 to 38:
five legitimate recoveries and four rejected instruction-shaped names. The
remaining 489 occurrences are rejected: 269 incomplete/nonactionable quotations,
137 unsupported quotations, and 83 unsupported KDE associations. These counts
include repeated responses, and are not counts of unique requirements or an
accuracy score. Source-supported rejections were inspected as well as acceptances.
For example, an audit.rules command remains rejected when its quotation omits
the source's “If the file exists” condition.

## Complete-source coverage and omissions

An independent inventory reads assessed recommendation headings before each
`Profile Applicability:` section, including wrapped lines. Both documents have
117 unique assessed recommendation identifiers. Every one remains eligible under
the revised validator and appears complete in at least one chunk's source catalog.

Using the actual cached `google/gemma-3-1b-it` tokenizer, default 900-token source
chunks, 64-token overlap, and the actual base/retry prompts:

| Source | Pages | Planned chunks | Planned three-strategy calls |
| --- | ---: | ---: | ---: |
| `docker-cis-v0.pdf` | 288 | 299 | 897 |
| `docker-cis-v1.pdf` | 293 | 346 | 1,038 |

Chunk offsets reconstruct every extracted character, and every complete directive
recognized by the full-document validator appears in a chunk catalog. Prompt and
retry overhead plus generated-token reserve fit the model context. These 1,935
calls are **planned, not completed**. This establishes coverage of extracted text
and indexed directives, not universal English requirement detection or model recall.

The accepted historical response associations cover only 22 of v0's 117 assessed
recommendation IDs and none of v1's. The logs are interrupted/partial, so those
figures cannot estimate the recall of a completed run. Required final full-document
deliverables and their semantic review remain outstanding.

## Verification commands

From `Task-1-Extractor/`, using the user's existing Python installation:

```bash
python3 -m pytest -q
PYTHONPATH=. python3 .cache/verification/accuracy-review/audit.py after
PYTHONPATH=. python3 .cache/verification/accuracy-review/check_coverage.py
PYTHONPATH=. python3 .cache/verification/accuracy-review/smoke.py
```

At the end of this accuracy review, the full offline suite passed **417 tests**, with five PyMuPDF/SWIG deprecation
warnings. Tests cover all six assignment functions, the new quality regressions,
base/retry prompt synchronization, literal TEXT labels, dictionary/YAML equality,
same-document inputs, and failure paths. Smoke output directories must be new;
the production writer refuses to overwrite prior YAMLs.

## Remaining limits

The final excerpt smoke run used the actual cached checkpoint on CPU, with four
PyTorch threads, on v0 page 17 and v1 page 20 (one-based physical PDF pages).
All three methods ran on both inputs: six actual calls, no retries. The returned
dictionaries matched their reloaded YAMLs, and the exact prompts matched the
templates used for that run. Artifacts are in
`.cache/verification/accuracy-review/gemma-prompt-review/`, including
`validation.json` and the complete TEXT log.

Both inputs retained the complete 1.1.3 auditing recommendation and “Audit all
Docker daemon activities.” V0 additionally retained the full audit-daemon restart
command. The outputs contain three KDEs for v0 and one for v1. Neither retained
the audit-rule insertion command; v1 also omitted the restart command. These
are explicit recall failures, despite successful execution and valid retained
associations. Earlier smoke outputs are preserved to show how changes affected
results, not to claim universal improvement from prompt wording.

The policy deliberately requires complete source quotations and local lexical
evidence. Parent-section context, paraphrases, unfamiliar aliases or grammatical
forms can still cause valid associations to be rejected. For example, a
`Container Images` KDE can fail a quotation that says only “images”; an alias
present only in an audit command is not evidence in another requirement. These
are conservative policy limits, not proof that rejected associations are false.
Different but related names can also remain separate.

The full v0/v1 model run and a requirement-by-requirement review of its final
outputs are still needed before claiming complete extraction accuracy. The
checkpoint quality-policy version was advanced, so older runs cannot silently
reuse prior validation results. Tasks 2–4 were not changed.

The subsequent requested complete-document execution, including its schema
failure and correction, is tracked in [the full-run report](FULL_DOCUMENT_RUN.md).
