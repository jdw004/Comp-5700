"""Argument and entry-point tests need no model or PDF dependencies."""
from pathlib import Path
import subprocess
import sys

import pytest

from src.task1.cli import build_parser, main
from src.task1.schemas import MODEL_ID


@pytest.mark.parametrize("arguments", [
    [], ["one.pdf"], ["one.pdf", "two.pdf", "three.pdf"],
    ["a.pdf", "b.pdf", "--device", "invalid"],
    ["a.pdf", "b.pdf", "--model-id", "google/gemma-3-1b"],
    ["a.pdf", "b.pdf", "--unknown"],
    ["a.pdf", "b.pdf", "--max-input-tokens", "0"],
    ["a.pdf", "b.pdf", "--max-new-tokens", "-1"],
    ["a.pdf", "b.pdf", "--max-new-tokens", "abc"],
    ["a.pdf", "b.pdf", "--chunk-size-tokens", "0"],
    ["a.pdf", "b.pdf", "--overlap-tokens", "-1"],
    ["a.pdf", "b.pdf", "--overlap-tokens", "abc"],
    ["a.pdf", "b.pdf", "--chunk-size-tokens", "64", "--overlap-tokens", "64"],
])
def test_invalid_arguments_exit_two(arguments, capsys):
    with pytest.raises(SystemExit) as error:
        main(arguments)
    assert error.value.code == 2
    assert "error:" in capsys.readouterr().err


def test_parser_accepts_same_document_and_all_settings(tmp_path):
    args = build_parser().parse_args([
        "same.pdf", "same.pdf", "--output-dir", str(tmp_path / "out"),
        "--device", "cpu", "--cache-dir", str(tmp_path / "cache"),
        "--max-input-tokens", "8192", "--max-new-tokens", "512",
        "--chunk-size-tokens", "200", "--overlap-tokens", "0",
        "--local-files-only", "--quiet",
    ])
    assert args.pdf_paths == [Path("same.pdf"), Path("same.pdf")]
    assert args.output_dir == tmp_path / "out"
    assert args.cache_dir == tmp_path / "cache"
    assert args.model_id == MODEL_ID and args.device == "cpu"
    assert (args.max_input_tokens, args.max_new_tokens) == (8192, 512)
    assert (args.chunk_size_tokens, args.overlap_tokens) == (200, 0)
    assert args.local_files_only and args.quiet


def test_module_help_runs_without_loading_dependencies():
    root = Path(__file__).resolve().parents[1]
    # Block heavy imports in a fresh interpreter to keep --help lightweight.
    script = """
import runpy, sys
for name in ('pymupdf', 'torch', 'transformers'):
    sys.modules[name] = None
sys.argv = ['src.task1', '--help']
runpy.run_module('src.task1', run_name='__main__')
"""
    result = subprocess.run([sys.executable, "-c", script], cwd=root,
                            capture_output=True, text=True, check=False)
    assert result.returncode == 0
    assert "PDF PDF" in result.stdout
    assert "--cache-dir" in result.stdout
    assert MODEL_ID in result.stdout


def test_missing_dependency_returns_actionable_nonzero_error():
    root = Path(__file__).resolve().parents[1]
    script = """
import runpy, sys
sys.modules['pymupdf'] = None
sys.argv = ['src.task1', 'one.pdf', 'two.pdf']
runpy.run_module('src.task1', run_name='__main__')
"""
    result = subprocess.run([sys.executable, "-c", script], cwd=root,
                            capture_output=True, text=True, check=False)
    assert result.returncode == 1
    assert "pip install -r requirements.txt" in result.stderr
    assert "Traceback" not in result.stderr
    assert "completed" not in result.stdout
