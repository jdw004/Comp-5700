"""COMP 5700 end-to-end runner: Task 1 (Extractor) -> Task 2 (Comparator) -> Task 3 (Executor).

Usage:
    run_project PDF1 PDF2 --dockerfiles dockerfiles.zip [--output-dir results]

This is the entry point packaged by PyInstaller (see build_binary.sh).
"""

import argparse
import json
from pathlib import Path
import sys
import unicodedata

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
for task_dir in ("Task-1-Extractor", "Task-2-Comparator", "Task-3-Executor"):
    candidate = ROOT / task_dir
    if candidate.is_dir():
        sys.path.insert(0, str(candidate))

import comparator  # noqa: E402  (Task 2)
import executor  # noqa: E402  (Task 3)
from src.task1 import cli as task1_cli  # noqa: E402  (Task 1)


def kde_yaml_paths(pdf1: Path, pdf2: Path, directory: Path) -> list[Path]:
    """Mirror Task 1's YAML naming, including the suffix used when both stems match."""
    stems = [pdf1.stem, pdf2.stem]
    if unicodedata.normalize("NFC", stems[0]).casefold() == unicodedata.normalize("NFC", stems[1]).casefold():
        stems = [f"{stem}-input{position}" for position, stem in enumerate(stems, 1)]
    return [directory / f"{stem}-kdes.yaml" for stem in stems]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="run_project",
        description="Run Tasks 1-3 of the COMP 5700 project on two Docker CIS PDFs.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("pdfs", metavar="PDF", nargs=2, type=Path, help="the two requirement PDFs, in order")
    parser.add_argument("--dockerfiles", type=Path, required=True, help="path to dockerfiles.zip")
    parser.add_argument("--output-dir", type=Path, default=Path("results"),
                        help="results go in OUTPUT_DIR/<pdf1>__<pdf2>/task{1,2,3}")
    parser.add_argument("--hadolint", help="path to Hadolint 2.15.1 (default: found on PATH)")
    parser.add_argument("--device", choices=["auto", "cuda", "mps", "cpu"], default="auto",
                        help="device for Gemma-3-1B inference")
    parser.add_argument("--workers", type=int, default=4, help="parallel Hadolint batches")
    parser.add_argument("--reuse-kdes", action="store_true",
                        help="skip Task 1 when both KDE YAML files already exist in the task1 folder")
    parser.add_argument("--resume", action="store_true", help="resume an interrupted Task 1 run")
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    for pdf in args.pdfs:
        if not pdf.is_file():
            print(f"ERROR: PDF not found: {pdf}", file=sys.stderr)
            return 1
    if not args.dockerfiles.is_file():
        print(f"ERROR: Dockerfile archive not found: {args.dockerfiles}", file=sys.stderr)
        return 1

    run_dir = args.output_dir / f"{args.pdfs[0].stem}__{args.pdfs[1].stem}"
    task1_dir, task2_dir, task3_dir = (run_dir / name for name in ("task1", "task2", "task3"))
    for directory in (task1_dir, task2_dir, task3_dir):
        directory.mkdir(parents=True, exist_ok=True)
    yaml_paths = kde_yaml_paths(*args.pdfs, task1_dir)

    # Task 1: Extractor
    if args.reuse_kdes and all(path.is_file() for path in yaml_paths):
        print(f"[Task 1] Reusing existing KDE files in {task1_dir}")
    else:
        print("[Task 1] Extracting KDEs with google/gemma-3-1b-it (this can take a long time)")
        task1_args = [str(args.pdfs[0]), str(args.pdfs[1]), "--output-dir", str(task1_dir),
                      "--device", args.device]
        if args.resume:
            task1_args.append("--resume")
        status = task1_cli.main(task1_args)
        if status != 0:
            print("ERROR: Task 1 failed; stopping.", file=sys.stderr)
            return status
    missing = [str(path) for path in yaml_paths if not path.is_file()]
    if missing:
        print(f"ERROR: Task 1 YAML output missing: {', '.join(missing)}", file=sys.stderr)
        return 1

    # Task 2: Comparator
    print("[Task 2] Comparing KDE YAML files")
    first, second = comparator.load_yaml_files(*yaml_paths)
    names_txt = comparator.compare_element_names(first, second, task2_dir / "name_differences.txt")
    reqs_txt = comparator.compare_element_requirements(first, second, task2_dir / "requirement_differences.txt")

    # Task 3: Executor
    print("[Task 3] Selecting Hadolint rules and scanning Dockerfiles")
    try:
        rules = executor.determine_rules(*executor.load_text_files(names_txt, reqs_txt),
                                         task3_dir / "selected_rules.txt")
        results = executor.execute_hadolint(
            args.dockerfiles, rules, args.hadolint, ("docker.io",), args.workers,
            lambda phase, done, total: print(f"  {phase}: {done:,}/{total:,}", file=sys.stderr, flush=True),
            task3_dir / ".checkpoints",
        )
        csv_path = executor.generate_csv(results, task3_dir / "scan_results.csv")
    except (OSError, ValueError, RuntimeError) as error:
        print(f"ERROR: Task 3 failed: {error}", file=sys.stderr)
        return 1
    # Same metadata files that Task 3's own command line writes.
    metadata = {key: value for key, value in results.attrs.items()
                if key not in ("files_scanned", "scan_errors")}
    metadata["files_scanned"] = len(results.attrs["files_scanned"])
    metadata["findings"] = len(results)
    (task3_dir / "scan_metadata.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    (task3_dir / "scan_errors.json").write_text(
        json.dumps(results.attrs.get("scan_errors", []), indent=2) + "\n", encoding="utf-8")

    print(f"\nDone. Results in {run_dir}")
    print(f"  Task 1 YAML: {yaml_paths[0].name}, {yaml_paths[1].name}")
    print(f"  Task 2 TEXT: {names_txt.name}, {reqs_txt.name}")
    print(f"  Task 3 CSV:  {csv_path}  ({len(results)} findings)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
