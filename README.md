# COMP 5700 — Security Automation Project

Each task lives in its own directory with its code, tests, inputs, and documentation.

| Task | Location | Status |
| --- | --- | --- |
| Task 1: Extractor | [Task-1-Extractor](Task-1-Extractor/README.md) | Implemented and tested; the complete two-PDF model run is still pending. |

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
generation settings, and checkpoint resume instructions. The existing local
`outputs/submission-v0-v1/` checkpoint moved with Task 1 and retains its saved calls.

## Run tests

From the repository root or from `Task-1-Extractor/`:

```bash
python3 -m pytest -q
```

Virtual environments, caches, and generated execution outputs are ignored by Git.
The `outputs/.gitkeep` file preserves the output directory in a fresh clone.
