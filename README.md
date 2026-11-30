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

The suite contains 509 tests: 492 for Task 1, 3 for Task 2, 4 for Task 3,
and 10 integration tests for the local pull launcher. All 509 passed locally
on November 30, 2026, including when triggered by the launcher after a pull.

Virtual environments, caches, and local `outputs/` execution files are ignored
by Git. Reviewed Task 1 deliverables are committed separately under `submission/`.
The `outputs/.gitkeep` file preserves the output directory in a fresh clone.

### Automatically test after `git pull`

GitHub Actions runs tests on pushes and pull requests. A local `git pull` is
not a GitHub Actions event, so the project also provides a virtual-environment
Git launcher. Each contributor or fork owner enables it once in their clone:

```bash
python3 -m venv comp5700-venv
source comp5700-venv/bin/activate
python3 install.py
deactivate
source comp5700-venv/bin/activate
git pull
```

On Windows PowerShell, use `.\comp5700-venv\Scripts\Activate.ps1` to activate
and `python install.py` to install. If dependencies are already installed,
`python install.py --skip-dependencies` installs just the launcher.

Activation and `git pull` must run in the same shell session. If a command
runner starts a fresh shell for each command, invoke the installed launcher
directly from the repository root:

```bash
./comp5700-venv/bin/git pull
# If your existing environment is named .venv instead:
./.venv/bin/git pull
```

On Windows, the direct command is `.\comp5700-venv\Scripts\git.cmd pull`.
The launcher prints `[git pull] Running the project test suite...` followed by
pytest results. Seeing only `Already up to date.` means the launcher was not
used and tests did not run.

While this environment is active, ordinary `git pull` runs the entire pytest
suite after a successful pull, including fast-forward, merge, rebase, and
"Already up to date" results. It also works from a subdirectory and with
`git -C PATH pull`. Test output appears in the terminal; a test failure returns
a nonzero status and does not undo the pull. Failed pulls, other Git commands,
and pulls in unrelated repositories retain normal Git behavior.

Setup is required in each clone: cloned repositories cannot automatically
install local commands. Deactivating the environment restores ordinary `git`
behavior; the direct launcher command above still works. Invoking the system
Git binary directly bypasses the launcher. No system Git binary or Git hooks are
modified. GitHub Actions continues to provide the remote test logs.

## Task 4: Repository Organization

### Team

| Name | Banner ID | University email |
| --- | --- | --- |
| John Welch | 904297421 | jdw0156@auburn.edu |
| Jordan Lee | 904211138 | jtl0071@auburn.edu |
| Carson Cole | 904294571 | cmc0277@auburn.edu |

**LLM used for Task 1:** [`google/gemma-3-1b-it`](https://huggingface.co/google/gemma-3-1b-it) (Gemma-3-1B, instruction-tuned)

### Files

- [`requirements.txt`](requirements.txt): pinned libraries used for Tasks 1-3, testing, and packaging.
- [`install.py`](install.py): installs dependencies and enables local tests after `git pull` in the virtual environment.
- [`.github/workflows/tests.yml`](.github/workflows/tests.yml): runs every Task 1, 2, and 3 test case on each push and pull request (including from forks); pushes to `main` also build the binary for Linux, macOS, and Windows. Logs are on the repository's **Actions** tab.
- [`run_project.py`](run_project.py): end-to-end runner (Task 1 → Task 2 → Task 3), the PyInstaller entry point.
- [`build_binary.sh`](build_binary.sh): builds `dist/run_project` with PyInstaller.

### Prerequisites

1. **Gemma access:** accept the license at https://huggingface.co/google/gemma-3-1b-it,
   then run `hf auth login` (or set `HF_TOKEN` in your environment).
2. **Hadolint 2.15.1** on your `PATH`, or passed with `--hadolint PATH`
   ([releases](https://github.com/hadolint/hadolint/releases/tag/v2.15.1)).
3. **`dockerfiles.zip`** from the course page.

### Build the binary in a Python virtual environment

```bash
python3 -m venv comp5700-venv
source comp5700-venv/bin/activate
pip install -r requirements.txt
./build_binary.sh            # produces dist/run_project
```

Prebuilt binaries are also attached as artifacts to each successful
[Tests workflow run](https://github.com/jdw004/Comp-5700/actions/workflows/tests.yml) on `main`.

Download the artifact for your operating system and unzip it. Linux and macOS
artifacts contain a tar archive that preserves the binary's executable permission.
From the repository root, extract it into `dist/` before using the commands below:

```bash
mkdir -p dist
tar -xzf /path/to/run_project-Linux.tar.gz -C dist
# On macOS, use run_project-macOS.tar.gz instead.
./dist/run_project --help
```

The Windows artifact contains `run_project.exe`; place it in `dist/` and run
`.\dist\run_project.exe --help` in PowerShell. The documented `comp5700-venv/`
directory is excluded from Git.

### Run the five input combinations

Outputs go to `results/<pdf1>__<pdf2>/task1`, `task2`, and `task3`.

```bash
PDFS=Task-1-Extractor
ZIP=/path/to/dockerfiles.zip
./dist/run_project $PDFS/docker-cis-v0.pdf $PDFS/docker-cis-v1.pdf --dockerfiles $ZIP   # Input-1
./dist/run_project $PDFS/docker-cis-v0.pdf $PDFS/docker-cis-v2.pdf --dockerfiles $ZIP   # Input-2
./dist/run_project $PDFS/docker-cis-v1.pdf $PDFS/docker-cis-v2.pdf --dockerfiles $ZIP   # Input-3
./dist/run_project $PDFS/docker-cis-v1.pdf $PDFS/docker-cis-v1.pdf --dockerfiles $ZIP   # Input-4
./dist/run_project $PDFS/docker-cis-v2.pdf $PDFS/docker-cis-v2.pdf --dockerfiles $ZIP   # Input-5
```

The students involved in this project would like to acknowledge the use of Codex by OpenAI and Claude by Anthropic. The tools aided in code development for the tasks.

Without building, the same runner works directly: `python3 run_project.py PDF1 PDF2 --dockerfiles ZIP`.
Options: `--device cpu|cuda|mps`, `--hadolint PATH`, `--resume` (continue an interrupted
Task 1 run), and `--reuse-kdes` (skip Task 1 if its YAML files already exist).
