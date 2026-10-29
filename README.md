# COMP 5700 — Security Automation Project

Each task lives in its own directory with its code, tests, inputs, and documentation.

| Task | Location | Status |
| --- | --- | --- |
| Task 1: Extractor | [Task-1-Extractor](Task-1-Extractor/README.md) | Complete v0/v1 GPU run; reviewed YAMLs, model log, and 492 passing tests. |
| Task 2: Comparator | [Task-2-Comparator](Task-2-Comparator/README.md) | Name and requirement diffs of the v0/v1 YAMLs, with 3 passing tests. |
| Task 3: Executor | [Task-3-Executor](Task-3-Executor/README.md) | Full archive processed: 397,567 Dockerfiles, 147,588 findings, CSV and error report; 4 passing tests. |

Each completed implementation and its submission files live in the corresponding task folder.

```text
Comp-5700/
├── README.md
├── pytest.ini
├── Task-2-Comparator/  # TEXT difference reports
├── Task-3-Executor/    # Hadolint executor, tests, and CSV output
└── Task-1-Extractor/
    ├── README.md
    ├── PROMPT.md
    ├── requirements.txt
    ├── docker-cis-v0.pdf
    ├── docker-cis-v1.pdf
    ├── docker-cis-v2.pdf
    ├── src/task1/       # Six required functions and CLI
    ├── tests/          # Offline pytest tests
    ├── docs/           # Task 1 implementation and verification notes
    └── outputs/        # Local YAML outputs and model execution logs
```

## Run Task 1

Run commands from the task directory:

```bash
cd Task-1-Extractor
python3 -m src.task1 docker-cis-v0.pdf docker-cis-v1.pdf --output-dir outputs
```

See the [Task 1 README](Task-1-Extractor/README.md) for dependencies, Gemma access,
generation settings, and checkpoint resume instructions. Completed Task 1
outputs are tracked in [Task-1-Extractor/submission/v0-v1](Task-1-Extractor/submission/v0-v1/README.md),
including both reviewed YAMLs and the unchanged TEXT model log.

## Run Task 2

From the repository root, compare the reviewed Task-1 v0/v1 YAML files:

```bash
python3 -m pip install "PyYAML>=6,<7"
python3 Task-2-Comparator/comparator.py
```

Task 2 writes [name_differences.txt](Task-2-Comparator/submission/name_differences.txt)
and [requirement_differences.txt](Task-2-Comparator/submission/requirement_differences.txt).
These are the default inputs for Task 3. To compare another pair, supply two YAML
paths after `comparator.py`.

See the [Task 2 README](Task-2-Comparator/README.md) for the three functions,
comparison behavior, output formats, and test command.

## Run Task 3

```bash
python3 -m pip install -r Task-3-Executor/requirements.txt
python3 Task-3-Executor/executor.py /path/to/dockerfiles.zip
```

See the [Task 3 README](Task-3-Executor/README.md) for Hadolint installation,
mapping coverage, registry policy, and CSV format. The executor extracts into a
temporary folder and removes it automatically. Completed results are in
[Task-3-Executor/submission](Task-3-Executor/submission/scan_results.csv).

## Run tests

From the repository root or from `Task-1-Extractor/`:

```bash
python3 -m pytest -q
```

Virtual environments, caches, and local `outputs/` execution files are ignored
by Git. Reviewed Task 1 deliverables are committed separately under `submission/`.
The `outputs/.gitkeep` file preserves the output directory in a fresh clone.
