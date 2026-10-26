# COMP 5700 — Security Automation Project

Each task lives in its own directory with its code, tests, inputs, and documentation.

| Task | Location | Status |
| --- | --- | --- |
| Task 1: Extractor | [Task-1-Extractor](Task-1-Extractor/README.md) | Complete v0/v1 GPU run; reviewed YAMLs, model log, and 492 passing tests. |
| Task 2: Comparator | [Task-2-Comparator](Task-2-Comparator/README.md) | Name and requirement diffs of the v0/v1 YAMLs, with 3 passing tests. |

The remaining tasks can be added alongside `Task-1-Extractor/` when their implementation begins.

```text
Comp-5700/
├── README.md
├── pytest.ini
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

## Run tests

From the repository root or from `Task-1-Extractor/`:

```bash
python3 -m pytest -q
```

Virtual environments, caches, and local `outputs/` execution files are ignored
by Git. Reviewed Task 1 deliverables are committed separately under `submission/`.
The `outputs/.gitkeep` file preserves the output directory in a fresh clone.
