"""Exercise ordinary git pull against local repositories, without network access."""

import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("project_install", ROOT / "install.py")
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


@pytest.fixture
def checkout(tmp_path):
    search = os.pathsep.join(entry for entry in os.environ["PATH"].split(os.pathsep)
                            if Path(entry).resolve() != Path(sys.executable).parent.resolve())
    real_git = shutil.which("git", path=search)
    assert real_git, "Git is required for the pull integration tests"
    environment = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                       GIT_AUTHOR_NAME="Test", GIT_AUTHOR_EMAIL="test@example.invalid",
                       GIT_COMMITTER_NAME="Test", GIT_COMMITTER_EMAIL="test@example.invalid")

    def git(directory, *arguments):
        return subprocess.run([real_git, "-C", str(directory), *arguments], env=environment,
                              text=True, capture_output=True, check=True)

    origin = tmp_path / "origin"
    origin.mkdir()
    git(origin, "init", "-b", "main")
    (origin / "scripts").mkdir()
    shutil.copy2(ROOT / "scripts/git_pull.py", origin / "scripts/git_pull.py")
    (origin / "pytest.ini").write_text("[pytest]\ntestpaths = test_scan.py\n")
    (origin / "test_scan.py").write_text(
        "from pathlib import Path\n"
        "def test_scan():\n"
        "    Path('tests-ran').write_text('yes')\n"
        "    assert not Path('fail-tests').exists()\n"
    )
    git(origin, "add", ".")
    git(origin, "commit", "-m", "Initial")
    local = tmp_path / "checkout with spaces"
    git(tmp_path, "clone", str(origin), str(local))
    binaries = tmp_path / "venv bin"
    binaries.mkdir()
    installer.install_launchers(binaries, sys.executable, local / "scripts/git_pull.py", real_git)
    environment["PATH"] = str(binaries) + os.pathsep + environment["PATH"]

    def command(*arguments, cwd=local):
        # Use the actual generated launcher, with its quoting and exit status.
        if os.name == "nt":
            return subprocess.run([str(binaries / "git.cmd"), *arguments], cwd=cwd,
                                  env=environment, text=True, capture_output=True)
        return subprocess.run(["git", *arguments], cwd=cwd, env=environment,
                              text=True, capture_output=True)

    return origin, local, git, command


@pytest.mark.parametrize("mode", ["up-to-date", "fast-forward", "merge", "rebase", "subdirectory", "global-options"])
def test_successful_pull_runs_tests(checkout, mode):
    origin, local, git, command = checkout
    if mode != "up-to-date":
        (origin / "upstream.txt").write_text("new content")
        git(origin, "add", ".")
        git(origin, "commit", "-m", "Upstream change")
    if mode in {"merge", "rebase"}:
        (local / "local.txt").write_text("local content")
        git(local, "add", ".")
        git(local, "commit", "-m", "Local change")
    if mode == "global-options":
        result = command("-c", "color.ui=false", "-C", str(local), "pull", cwd=local.parent)
    elif mode == "subdirectory":
        result = command("pull", cwd=local / "scripts")
    else:
        arguments = ["--rebase"] if mode == "rebase" else ["--no-rebase", "--no-edit"]
        result = command("pull", *arguments)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (local / "tests-ran").read_text() == "yes"
    assert "1 passed" in result.stdout
    if mode != "up-to-date":
        assert (local / "upstream.txt").exists()


def test_test_failure_returns_nonzero_without_undoing_pull(checkout):
    origin, local, git, command = checkout
    (origin / "fail-tests").touch()
    git(origin, "add", ".")
    git(origin, "commit", "-m", "Failing tests")
    result = command("pull")
    assert result.returncode == 1
    assert (local / "tests-ran").exists()
    assert (local / "fail-tests").exists()
    assert "pulled changes remain" in result.stderr


def test_failed_pull_and_other_commands_do_not_run_tests(checkout):
    _, local, _, command = checkout
    assert command("status", "--short").returncode == 0
    assert not (local / "tests-ran").exists()
    assert command("pull", "missing-remote").returncode != 0
    assert not (local / "tests-ran").exists()


def test_unrelated_repository_is_unaffected(checkout):
    origin, local, git, command = checkout
    other = local.parent / "other"
    git(local.parent, "clone", str(origin), str(other))
    result = command("-C", str(other), "pull")
    assert result.returncode == 0, result.stderr
    assert not (other / "tests-ran").exists()
    assert not (local / "tests-ran").exists()


def test_setup_preserves_existing_git_command(tmp_path):
    executable = tmp_path / "git"
    executable.write_text("existing command")
    with pytest.raises(RuntimeError, match="Refusing to overwrite"):
        installer.install_launchers(tmp_path, sys.executable, ROOT / "scripts/git_pull.py", "/usr/bin/git")
    assert executable.read_text() == "existing command"
