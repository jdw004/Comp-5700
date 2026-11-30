#!/usr/bin/env bash
# Build the COMP 5700 project binary with PyInstaller.
# Run from the repository root inside an activated virtual environment:
#   python3 -m venv comp5700-venv && source comp5700-venv/bin/activate
#   pip install -r requirements.txt
#   ./build_binary.sh
# Output: dist/run_project (dist/run_project.exe on Windows)
set -euo pipefail
cd "$(dirname "$0")"

SEP=":"
case "$(uname -s)" in MINGW*|MSYS*|CYGWIN*) SEP=";" ;; esac

python -m PyInstaller \
  --onefile \
  --name run_project \
  --noconfirm \
  --clean \
  --paths Task-1-Extractor \
  --paths Task-2-Comparator \
  --paths Task-3-Executor \
  --collect-submodules src.task1 \
  --hidden-import comparator \
  --hidden-import executor \
  --add-data "Task-3-Executor/rule_catalog.json${SEP}." \
  --collect-data transformers \
  --copy-metadata transformers \
  --copy-metadata tokenizers \
  --copy-metadata huggingface_hub \
  --copy-metadata safetensors \
  --copy-metadata torch \
  --copy-metadata tqdm \
  --copy-metadata regex \
  --copy-metadata requests \
  --copy-metadata packaging \
  --copy-metadata filelock \
  --copy-metadata numpy \
  --copy-metadata pyyaml \
  run_project.py

echo "Built: dist/run_project"
