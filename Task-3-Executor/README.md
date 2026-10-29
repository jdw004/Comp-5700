# Task 3: Executor

Reads Task 2's name and requirement difference reports, maps the changed elements
to Hadolint rules, scans Dockerfiles inside a ZIP, and exports finding counts.

## Deliverables

| Required function | Source in `executor.py` |
| --- | --- |
| Automatically load both Task-2 TEXT files | `load_text_files()` |
| Determine differences and write applicable rules | `determine_rules(names_text, requirements_text)` |
| Execute Hadolint and return a pandas DataFrame | `execute_hadolint(archive_path, rules_path)` |
| Generate the required CSV | `generate_csv(results)` |

`tests/test_executor.py` contains four test cases, one per required function.
The executor test uses a simulated CLI response so the tests run offline.
The example CSV is separately generated with the actual Hadolint executable.

## Completed assignment scan

The full archive was processed on October 29, 2026 with Hadolint 2.15.1,
the Task-2 submission reports, and `docker.io` as the trusted registry.

| Result | Count |
| --- | ---: |
| Original Dockerfile paths processed | 397,567 |
| Unique Dockerfile contents | 178,527 |
| Findings | 147,588 |
| Aggregated CSV rows | 131,142 |
| Files with findings | 128,381 |
| Files with parser errors | 2,546 |
| Files triggering an internal Hadolint error | 2 |

Deliverables: [scan_results.csv](submission/scan_results.csv),
[selected_rules.txt](submission/selected_rules.txt),
[scan_metadata.json](submission/scan_metadata.json), and
[scan_errors.json](submission/scan_errors.json). The CSV contains 84,033 DL3009
findings, 55,861 DL3026 findings, and 7,694 DL3064 findings.

The 2,548 files listed in the error report could not be fully checked and should
not be counted as passing. Two files triggered Hadolint's internal
`Data.Text.Internal.Fusion.Common.index: Index too large` error in DL3000;
the executor isolated these failures and continued with the remaining files.
The temporary extraction folder was removed; the source ZIP is unchanged.

Validation: all four Task-3 tests and all three Task-2 tests passed. Real Hadolint
checks covered selected/all-rule modes, multiple batches, parser errors, default
severities, and checkpoint reuse. The final CSV's headers, per-rule counts,
default severities, and original archive paths were verified.

## Install and run

From the repository root, with Python 3.10 or later:

```bash
python3 -m pip install -r Task-3-Executor/requirements.txt
python3 Task-3-Executor/executor.py /path/to/dockerfiles.zip
python3 -m pytest -q Task-3-Executor/tests
```

Install [Hadolint 2.15.1](https://github.com/hadolint/hadolint/releases/tag/v2.15.1)
for your platform. The executor looks on PATH and then in `.tools/hadolint`;
`--hadolint /path/to/hadolint` overrides discovery. The version is checked because
the mapping uses newer rules, including DL3064, and a versioned severity catalog.

Without arguments, the input ZIP defaults to `Task-3-Executor/dockerfiles.zip`.
The executor automatically extracts Dockerfiles into a temporary folder, runs
Hadolint on that folder's files, and removes the folder afterward (including on
errors). The source ZIP remains unchanged. Identical Dockerfile contents share
one scan, and findings are reported separately for every original path. Scans run
in batches of up to 512 unique files with four workers by default. Only
Dockerfile contents are passed to the linter;
images are never built and Dockerfile commands are never executed.
Files named `Dockerfile`, `Dockerfile.*`, or `*.Dockerfile` are scanned recursively
(case insensitive). Other archive members and macOS metadata are skipped.

Optional arguments: `--names PATH`, `--requirements PATH`, `--output-dir PATH`,
`--hadolint PATH`, `--workers N`, `--checkpoint-dir PATH`, and repeatable
`--trusted-registry HOST`.
The two TEXT inputs default to the existing Task-2 submission regardless of the
working directory. Output defaults to `Task-3-Executor/submission/`.

The CLI saves completed batches under `.cache/hadolint/` (ignored by Git).
Rerunning the same command after an interruption reuses those scan results.
The archive is still read and temporary files are prepared again. Checkpoints
are keyed by the archive contents, Hadolint catalog, and scan settings; changing
these starts a separate cache. Transient process failures and timeouts are retried.

## Rule mapping and limitations

Task-2 inputs already contain differences. They are not compared against each
other. Only when **both** contain their no-differences messages does Task 3 write
the exact `NO DIFFERENCES FOUND` sentinel. Otherwise it writes sorted rule IDs,
one per line. `selected_rules.mapping.json` records every input difference and
its mapped rules; an empty rule list identifies an unsupported difference.

The provided Task-2 reports select:

| Changed element | Rule | Scope of the mapping |
| --- | --- | --- |
| Containers base images | [DL3026](https://github.com/hadolint/hadolint/wiki/DL3026) | Restricts base-image registries; does not establish that an image is secure or signed. |
| Secrets | [DL3064](https://github.com/hadolint/hadolint/blob/v2.15.1/src/Hadolint/Rule/DL3064.hs) | Detects suspicious ARG/ENV variable names; not every possible embedded secret. |
| Update Instructions | [DL3009](https://github.com/hadolint/hadolint/blob/v2.15.1/src/Hadolint/Rule/DL3009.hs) | Partial match: detects apt update without same-instruction cleanup. Does not enforce the entire CIS requirement or check standalone yum update. |

The manually curated mapping also supports ADD/COPY (DL3020), container USER
(DL3002), and HEALTHCHECK (DL3057) for other Task-2 inputs. Names are normalized
for case and surrounding whitespace. Extend `MAPPINGS` for additional element
names after reviewing the corresponding rule; arbitrary names are not inferred.

Host auditing, daemon settings, runtime `docker exec --user=root`, resource limits,
swarm secrets, and other runtime controls have no equivalent Dockerfile check in
this mapping. They remain in the mapping report without invented rule IDs.
If differences exist but **none** map, the program raises an error: the assignment
does not define a third output state, and claiming no differences would be false.

DL3026 requires a registry policy. This project uses **docker.io** as an explicit
default assumption. Override it with `--trusted-registry` for the actual policy;
the chosen registries are saved in `scan_metadata.json`.

Hadolint has [ignore settings but no inclusion flag](https://github.com/hadolint/hadolint/blob/v2.15.1/README.md#cli).
Selected mode configures the complement of the selected rule IDs as ignored,
covering both four-digit DL and ShellCheck SC namespaces, including emitted rules
missing from Hadolint's README catalog. Thus exclusion occurs
in Hadolint, rather than running an unrestricted scan and filtering the DataFrame.
All-rules mode has no exclusions. Rules with default severity `ignore` are enabled
for the scan, and their original severity is restored in the results. External
Hadolint environment/config overrides and inline ignore comments cannot suppress
the requested checks. Policy-dependent label rules retain their default schema;
the assignment does not supply required labels.

## CSV and scan results

The CSV has exactly `FilePath,DefaultSeverity,RULEID,COUNT`. `FilePath` is relative
to the ZIP, and `COUNT` is the number of findings for that file, severity, and rule.
Clean files have no finding rows. A successful scan with no findings produces a
header-only CSV; missing archives and empty archives raise errors.
Malformed Dockerfiles and individual linter failures are recorded separately in
`scan_errors.json` so they are not mistaken for clean files or allowed to stop the
rest of a large dataset. Failed batches are split to isolate individual failures.
In all-rules mode, Hadolint parser diagnostics (DL1000) also appear in the CSV;
in selected mode they appear only in the error report. `scan_metadata.json`
records the total paths, unique contents, findings, and files with scan errors.
The DataFrame additionally preserves line, column, and message for each finding.

`rule_catalog.json` records default severities from the official versioned
[Hadolint rules table](https://github.com/hadolint/hadolint/blob/v2.15.1/README.md#rules).
ShellCheck severities come from the unmodified CLI output.

`examples/` contains a small synthetic ZIP and its real scan results for verifying
the pipeline. These examples are **not** the assignment's dockerfiles.zip dataset.
The full assignment CSV is available under `submission/` as described above.

The large assignment ZIP is excluded from Git. After placing it at
`Task-3-Executor/dockerfiles.zip`, the complete pipeline runs with:

```bash
python3 Task-3-Executor/executor.py
```
