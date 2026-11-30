"""Forward Git commands, then test this checkout after a successful pull.

Installed only in the project's virtual environment by install.py. No Git
configuration or system executable is changed.
"""

from pathlib import Path
import subprocess
import sys


def pull_options(arguments):
    """Return Git's global options when the actual subcommand is pull."""
    index = 0
    with_value = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env"}
    while index < len(arguments):
        argument = arguments[index]
        if argument in with_value:
            index += 2
        elif argument.startswith("-"):
            index += 1
        else:
            return arguments[:index] if argument == "pull" else None
    return None


def main(arguments=None):
    arguments = list(sys.argv[1:] if arguments is None else arguments)
    if len(arguments) < 3 or arguments[0] != "--real-git" or arguments[2] != "--":
        raise SystemExit("Use the virtual-environment Git launcher installed by install.py")
    binary, arguments = arguments[1], arguments[3:]
    options = pull_options(arguments)
    project = Path(__file__).resolve().parent.parent
    is_project_pull = False
    if options is not None:
        location = subprocess.run(
            [binary, *options, "rev-parse", "--show-toplevel"],
            capture_output=True, text=True,
        )
        is_project_pull = location.returncode == 0 and Path(location.stdout.strip()).resolve() == project
    status = subprocess.run([binary, *arguments]).returncode
    if status or not is_project_pull:
        return status
    print("\n[git pull] Running the project test suite...", flush=True)
    status = subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=project).returncode
    if status:
        print("[git pull] Git succeeded, but tests failed. The pulled changes remain in place.",
              file=sys.stderr, flush=True)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
