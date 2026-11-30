"""Install project dependencies and a virtual-environment Git pull test launcher."""

import argparse
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

MARKER = "COMP5700 pull-test launcher"
ROOT = Path(__file__).resolve().parent


def install_launchers(directory, python, script, real_git):
    """Write launchers for POSIX shells and, on Windows, PowerShell/cmd."""
    command = [str(python), str(script), "--real-git", str(real_git), "--"]
    launchers = {
        directory / "git": "#!/bin/sh\n# " + MARKER + "\nexec "
        + shlex.join([value.replace("\\", "/") if os.name == "nt" else value for value in command])
        + ' "$@"\n',
    }
    if os.name == "nt":
        if (directory / "git.exe").exists():
            raise RuntimeError(f"An existing git.exe would override the launcher in {directory}")
        # Percent expansion also occurs inside cmd.exe's double quotes.
        quoted = " ".join('"' + value.replace("%", "%%") + '"' for value in command)
        launchers[directory / "git.cmd"] = "@echo off\r\n@rem " + MARKER + "\r\n" + quoted + " %*\r\n"
    for path in launchers:
        if path.exists() and MARKER not in path.read_text(encoding="utf-8", errors="replace"):
            raise RuntimeError(f"Refusing to overwrite an existing Git command: {path}")
    for path, content in launchers.items():
        path.write_text(content, encoding="utf-8", newline="")
        path.chmod(path.stat().st_mode | 0o111)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-dependencies", action="store_true",
                        help="install only the launcher when requirements are already installed")
    args = parser.parse_args()
    if sys.prefix == sys.base_prefix:
        parser.error("Activate a Python virtual environment first; see README.md")
    directory = Path(sys.executable).absolute().parent
    search_path = os.pathsep.join(
        entry for entry in os.environ.get("PATH", "").split(os.pathsep)
        if Path(entry).resolve() != directory.resolve()
    )
    real_git = shutil.which("git", path=search_path)
    if real_git is None:
        parser.error("Install Git and make it available on PATH first")
    if not args.skip_dependencies:
        subprocess.run([sys.executable, "-m", "pip", "install", "-r", str(ROOT / "requirements.txt")], check=True)
    install_launchers(directory, sys.executable, ROOT / "scripts" / "git_pull.py", real_git)
    print("Installed pull tests in", directory)
    print("Reactivate this virtual environment to clear cached command paths.")
    print("Then ordinary git pull runs tests after each successful pull in this checkout.")


if __name__ == "__main__":
    main()
