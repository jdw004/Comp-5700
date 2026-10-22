# Task 1 requirement quality and dictionary interface

Current Task 1 status: the completed Windows GPU run, policy-7 reviewed YAMLs,
492 passing tests, and known omissions are documented in
[COMPLETED_RUN_REVIEW.md](COMPLETED_RUN_REVIEW.md). The development-run evidence
below is historical and retains its original results.

## Requirement acceptance

Policy version 6 recognizes unquoted `sshd` and “SSH daemon” as the same security
entity for association checks. A real chunk-size benchmark exposed the previous
false rejection of `sshd` paired with “The SSH daemon should not be running within
the container.” This does not relax requirement matching or equate SSH clients,
configuration files, paths, or quoted literal identifiers with the daemon.
The same policy also normalizes `apparmor`, `APPARMOR`, and `AppArmor` consistently;
the earlier camel-case split incorrectly rejected the lowercase product name.
Other products and unsupported settings remain distinct.

JSON validation checks shape; `RequirementValidator` in `src/task1/quality.py`
checks the source evidence before consolidation can publish YAML. The model
still selects every KDE and association. This validator does not discover KDEs,
fill missing requirement text, or generate substitute model responses.

Each prompt includes the full original chunk followed by a JSON list of its
eligible complete source quotations (`{source_directives}` in `PROMPT.md`).
This gives the model exact text to copy instead of fragments. Gemma still
identifies KDEs and selects their associations using all three strategies;
the catalog contains no generated KDEs. Chunk planning measures the entire
rendered prompt, including this list and the retry suffix, with the tokenizer.
Final validation uses the full source document, so a chunk beginning in an audit
section cannot turn its explanatory text into accepted source evidence.

A returned requirement must match a complete source directive, with whitespace
and Unicode NFC normalization only. Numbered recommendation headings retain their
wrapped lines. Complete unnumbered imperative or modal directives are also
eligible, including remediation instructions and explicit conditions. Explicit
controls in Description sections are eligible too; their surrounding explanatory
sentences are not automatically promoted to requirements. Audit, rationale and
other explanatory sections are excluded as normative evidence; a new assessed
recommendation heading starts a new eligible unit.
Table-of-contents locators and dangling directive tails are rejected.

Completeness uses the actual final token, preserving numeric and technical
values such as `644`, `1000:1000`, paths and quoted values. Known page markers,
footers and adjacent blank lines are ignored when joining a visible continuation.
Conditions such as “unless explicitly authorized” remain part of the complete
directive even when the preceding page ends with a period. A new numbered
recommendation or section is not joined. Unfinished page tails with missing text
or an uncertain boundary are rejected instead of accepted without qualification.
Command/configuration lead-ins retain their following values across blank lines.
A complete imperative inside an unconditional source example may also stand on
its own. A preceding condition or later exception prevents detaching that example.
Sequenced instructions such as “Then, restart…” retain the actual command.

The exact quotation can omit its identifier or terminal assessment label only
when the **entire directive body** matches one unique source unit. In that case,
the existing source identifier and label are restored. A suffix such as
`root:root (Manual)` cannot match that rule and is never expanded. Conditions,
negation and values cannot be dropped. Ambiguous matches to different source
identifiers are rejected.

Every association is checked independently. All meaningful words in the KDE
name must be evidenced in that directive, allowing case folding, simple plural
forms, camel-case segmentation and a few documented lexical forms in
`WORD_FORMS` (for example `dir`/`directory`, `scanned`/`scanning`,
`bound`/`binding`, and `rootfs`/`root file system`). Prohibiting exposure of a
resource supplies evidence for access to that same resource, but not ownership
or permissions. The generic domain word `Docker`
and grammatical connectors alone do not establish an entity. Paths, flags and
quoted identifiers preserve case; account/group values and numeric settings
cannot be swapped. A requirement elsewhere in the PDF cannot support the current
association. Instruction sentences and numeric identifiers are not KDE names.
An ambiguous action word alone does not disqualify a name: `Audit logs` is a
valid local entity phrase in “Retain audit logs for seven days.” A whole copied
directive, a predicate clause (including “secrets are not stored…”), or an action
phrase following negation is rejected. Technical identifiers containing words
such as `is` are preserved, and paths may be followed by sentence punctuation.

Consequently, the reported mount-point explanation is rejected, a trailing
ownership value is rejected, and a permissions KDE cannot inherit an ownership
requirement just because both concepts appear in the document. A full wrapped
ownership recommendation with a matching file/ownership KDE remains valid.

This is a deliberately conservative English/CIS acceptance policy, not a general
semantic proof. It can reject valid synonyms, aliases mentioned only in audit
commands, unfamiliar grammatical forms, or continuations obscured by unfamiliar
headers or paragraph layout. For example, `DockerRootDir` in a command is insufficient
here to associate that name with a title that only specifies a container
partition. Such a result needs explicit evidence or review; the program does not
guess. Complete source chunk coverage is distinct from extraction recall.

Rejection counts and reasons are logged during consolidation; DEBUG logging adds
the individual association. Raw model responses and structural parsing statuses
remain unchanged evidence. If either document has no accepted KDEs, the pipeline
fails without publishing either YAML file. The quality policy version and actual
prompt templates are part of the resume fingerprint, so older checkpoints cannot
silently bypass the updated policy.

## Explicit nested dictionary output

`extract_kdes_with_gemma` returns `ExtractionResult`, which now **is a dictionary
subclass**, keyed by input position. Execution metadata remains in attributes,
not dictionary entries:

```python
result = extract_kdes_with_gemma(documents, output_dir="outputs/new-run")
assert isinstance(result, dict)
first_document = result["input1"]
second_document = result["input2"]
plain_dictionary = result.to_dict()  # type(plain_dictionary) is dict
first_plain_dictionary = result.documents[0].to_dict()
```

Each document dictionary has exactly the assignment structure:

```python
{
    "element1": {
        "name": "KDE name",
        "requirements": ["complete source requirement"]
    }
}
```

The example above illustrates structure only. `input1`/`input2` preserve order
and identity for identical filenames. The dictionary payload for each position
equals `yaml.safe_load` of its YAML file. JSON serialization works directly.
`elements_to_dict` is the single converter used by the API and YAML writer.
`to_dict()` returns a detached plain snapshot with independent requirement lists.
Logs and file paths remain accessible through `.records`, `.log_path` and
`.yaml_paths`. Incomplete runs expose no final dictionary and `to_dict()` raises.

## Regression evidence

`tests/test_quality.py` covers the reported strings, wrapped complete directives,
conditions, negation, ambiguous identifiers, audit instructions, wrong resources,
wrong settings, technical case and mismatched values. `tests/test_extractor.py`
checks that bad associations never reach YAML, all-rejected runs fail, dictionary
payloads match both YAMLs, identical inputs remain independent, and checkpoint
policy changes are detected. Ordinary tests require no model download.

The latest reviewer cases were reproduced as 15 failing parameterized tests
before the follow-up fixes. Added coverage includes numeric/technical endings,
action/noun ambiguity, qualified page continuations, uncertain page tails, and
a generated two-page PDF passed through the real PDF extractor and consolidation.
The latest full suite passes **485 tests** with five PyMuPDF/SWIG deprecation
warnings (`python3 -m pytest -q`). The subsequent source/log audit added
regressions for legitimate Description controls, lexical forms, complete command
values, explanatory noun subjects, predicate KDEs, and conditional examples.
See [the accuracy and omissions review](ACCURACY_REVIEW.md) for the evidence and
the distinction between full-source inspection and actual model execution.

## Earlier real Gemma excerpt verification

The cached `google/gemma-3-1b-it` ran on CPU through the production extractor,
with `ModelConfig(device="cpu", local_files_only=True, max_new_tokens=256)`
and `torch.set_num_threads(4)`. Inputs were actual PDF page excerpts at
`.cache/verification/quality-control-inputs/docker-cis-v0-page124.pdf` and
`docker-cis-v1-page127.pdf`, created from the supplied PDFs. All three strategies
ran on both inputs: six genuine calls, no retry. Outputs and the full TEXT log
are in `.cache/verification/quality-dictionary-final/`.

Both returned input dictionaries equaled their reloaded YAML. Each retained
`daemon.json` with the complete source recommendation:
“3.17 Ensure that the daemon.json file ownership is set to root:root (Manual)”.
After the numeric/name/page follow-up fixes, the original raw responses were
revalidated using policy version 3; both YAMLs remained identical. That check
did not invoke the model again. `final-validation.json` records the results.
All six actual prompts also match the final prompt builders exactly.

An earlier mount-point excerpt run exposed instruction sentences used as KDE
names. Its artifacts are retained in
`.cache/verification/quality-catalog-before-name-guard/` and explicitly marked
as failing the final policy. The user's original reviewed YAML and failed-run
log were preserved. No full-benchmark run is claimed; extraction recall and
overall semantic quality remain unverified across the complete PDFs.
