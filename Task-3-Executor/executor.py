"""Task 3: load comparator reports, select Hadolint rules, scan, and export."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

import pandas as pd

TASK_DIR = Path(__file__).resolve().parent
TASK2_DIR = TASK_DIR.parent / "Task-2-Comparator" / "submission"
OUTPUT_DIR = TASK_DIR / "submission"
NO_DIFFERENCES = "NO DIFFERENCES FOUND"
NAME_SENTINEL = "NO DIFFERENCES IN REGARDS TO ELEMENT NAMES"
REQUIREMENT_SENTINEL = "NO DIFFERENCES IN REGARDS TO ELEMENT REQUIREMENTS"
RESULT_COLUMNS = ["FilePath", "DefaultSeverity", "RULEID", "Line", "Column", "Message"]
CSV_COLUMNS = ["FilePath", "DefaultSeverity", "RULEID", "COUNT"]
CATALOG = json.loads((TASK_DIR / "rule_catalog.json").read_text(encoding="utf-8"))

# Deliberately scoped to element names, so daemon users and swarm secrets do
# not get mistaken for Dockerfile USER and ARG/ENV instructions.
MAPPINGS = {
    "DL3026": {"containers base images", "container base images", "base images"},
    "DL3064": {"secrets", "dockerfile secrets"},
    "DL3009": {"update instructions"},
    "DL3020": {"add", "copy"},
    "DL3002": {"user", "container user"},
    "DL3057": {"healthcheck"},
}


def load_text_files(first=TASK2_DIR / "name_differences.txt",
                    second=TASK2_DIR / "requirement_differences.txt"):
    """Function 1: automatically read Task-2's two UTF-8 TEXT reports."""
    return tuple(Path(path).read_text(encoding="utf-8-sig") for path in (first, second))


def determine_rules(names_text, requirements_text,
                    output_path=OUTPUT_DIR / "selected_rules.txt"):
    """Function 2: write rule IDs or the no-differences sentinel.

    These inputs are already difference reports, not two original documents
    to compare with one another. A JSON sidecar preserves mapping coverage.
    Differences without any supported mapping raise instead of claiming none.
    """
    decisions = []
    for text, sentinel, source in (
        (names_text, NAME_SENTINEL, "names"),
        (requirements_text, REQUIREMENT_SENTINEL, "requirements"),
    ):
        if text.strip() in (sentinel, NO_DIFFERENCES):
            continue
        if not text.strip() or "NO DIFFERENCES" in text:
            raise ValueError(f"Empty or malformed {source} report")
        for line in text.splitlines():
            if not line.strip():
                continue
            element = line.split(",", 1)[0].strip().casefold()
            rules = sorted(rule for rule, names in MAPPINGS.items() if element in names)
            decisions.append({"source": source, "difference": line, "rules": rules})
    selected = sorted({rule for row in decisions for rule in row["rules"]})
    if decisions and not selected:
        raise ValueError("Differences exist, but none map to the supported Hadolint rules")
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(selected or [NO_DIFFERENCES]) + "\n", encoding="utf-8")
    path.with_suffix(".mapping.json").write_text(
        json.dumps({"hadolint_version": CATALOG["version"], "differences": decisions},
                   indent=2) + "\n", encoding="utf-8")
    return path


def execute_hadolint(archive_path=TASK_DIR / "dockerfiles.zip",
                     rules_path=OUTPUT_DIR / "selected_rules.txt",
                     hadolint=None, trusted_registries=("docker.io",),
                     workers=4, progress=None, checkpoint_dir=None):
    """Function 3: run the Hadolint CLI and return one DataFrame row per finding.

    Dockerfiles are extracted to a temporary folder and removed after the scan.
    Identical contents share a scan, with findings reported for every original path.
    Use Hadolint 2.15.1 to match the bundled default-severity catalog.
    """
    content = Path(rules_path).read_text(encoding="utf-8").strip()
    if workers < 1:
        raise ValueError("workers must be at least 1")
    selected = None if content == NO_DIFFERENCES else set(content.splitlines())
    defaults = CATALOG["default_severities"]
    if selected is not None and (not selected or not selected <= defaults.keys()):
        raise ValueError("Rules file must contain known rule IDs, one per line, or the sentinel")
    archive_path = Path(archive_path)
    if not archive_path.is_file():
        raise FileNotFoundError(f"Dockerfile archive not found: {archive_path}")
    local_binary = TASK_DIR / ".tools" / "hadolint"
    binary = hadolint or shutil.which("hadolint") or (str(local_binary) if local_binary.exists() else None)
    if binary is None:
        raise FileNotFoundError("Install Hadolint 2.15.1 or pass --hadolint PATH")
    binary = str(Path(binary).resolve()) if Path(binary).is_file() else str(binary)
    # Prevent external severity overrides/ignore settings from changing results.
    environment = {key: value for key, value in os.environ.items() if not key.startswith("HADOLINT_")}
    # Official Hadolint binaries otherwise start multiple Haskell capabilities
    # per process; parallel batches each need only one.
    environment["GHCRTS"] = "-N1"
    version = subprocess.run([binary, "--version"], capture_output=True, text=True,
                             check=True, timeout=30, env=environment).stdout
    if not re.search(r"\b" + re.escape(CATALOG["version"]) + r"\b", version):
        raise ValueError(f"Expected Hadolint {CATALOG['version']}; found {version.strip()}")
    if (selected is None or "DL3026" in selected) and not trusted_registries:
        raise ValueError("DL3026 needs at least one trusted registry")

    # Hadolint has no --only flag. Its ignored-rule configuration excludes the
    # complement of the selection across both four-digit namespaces. The README
    # catalog omits some emitted rules (e.g. DL3065), so it is not an ignore list.
    ignored = [] if selected is None else [
        f"{prefix}{number:04d}" for prefix in ("DL", "SC") for number in range(10000)
        if f"{prefix}{number:04d}" not in selected and f"{prefix}{number:04d}" != "DL1000"
    ]
    # Enable rules that Hadolint normally marks Ignore, but keep their original
    # severity in the returned data (required when running ALL available rules).
    enabled_ignored = [rule for rule, severity in defaults.items()
                       if severity == "ignore" and (selected is None or rule in selected)]
    config = {"ignored": ignored, "trustedRegistries": list(trusted_registries),
              "override": {"warning": enabled_ignored}}
    checkpoint_root = None
    if checkpoint_dir is not None:
        # Include the exact archive and scan settings, so changing either cannot
        # reuse stale results. Batch files are replaced atomically after success.
        fingerprint = hashlib.sha256()
        with archive_path.open("rb") as source:
            for block in iter(lambda: source.read(1024 * 1024), b""):
                fingerprint.update(block)
        fingerprint.update(json.dumps({"schema": 1, "catalog": CATALOG, "config": config},
                                      sort_keys=True).encode("utf-8"))
        checkpoint_root = Path(checkpoint_dir) / fingerprint.hexdigest()
        checkpoint_root.mkdir(parents=True, exist_ok=True)
    rows = []
    scanned = []
    errors = []
    seen = set()
    with tempfile.TemporaryDirectory(prefix="task3-") as temporary, zipfile.ZipFile(archive_path) as archive:
        config_path = Path(temporary) / "hadolint.json"
        config_path.write_text(json.dumps(config), encoding="utf-8")  # JSON is valid YAML.
        representatives = {}
        originals = {}
        members = sorted((item for item in archive.infolist() if not item.is_dir()),
                         key=lambda item: item.filename)
        candidates = []
        for member in members:
            path = PurePosixPath(member.filename)
            name = path.name.casefold()
            if "__MACOSX" in path.parts or not (
                name == "dockerfile" or name.startswith("dockerfile.") or name.endswith(".dockerfile")
            ):
                continue
            if path.is_absolute() or ".." in path.parts or "\\" in member.filename:
                raise ValueError(f"Unsafe archive path: {member.filename}")
            if member.filename in seen:
                raise ValueError(f"Duplicate archive path: {member.filename}")
            seen.add(member.filename)
            candidates.append(member)
        if not candidates:
            raise ValueError("Archive contains no Dockerfiles")
        if progress:
            progress("Extracting", 0, len(candidates))
        for index, member in enumerate(candidates):
            scanned.append(member.filename)
            data = archive.read(member)
            digest = hashlib.sha256(data).digest()
            if digest in representatives:
                originals[representatives[digest]].append(member.filename)
            else:
                # Short, generated paths avoid traversal and long CLI arguments.
                filename = f"files/{index // 4096}/{index}.Dockerfile"
                destination = Path(temporary) / filename
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(data)
                representatives[digest] = filename
                originals[filename] = [member.filename]
            if progress and ((index + 1) % 10000 == 0 or index + 1 == len(candidates)):
                progress("Extracting", index + 1, len(candidates))

        def scan_batch(batch):
            command = [binary, "--config", str(config_path), "--format", "json",
                       "--no-fail", "--disable-ignore-pragma", *batch]
            try:
                result = subprocess.run(command, text=True, encoding="utf-8", errors="replace",
                                        capture_output=True, timeout=60, env=environment, cwd=temporary)
            except subprocess.TimeoutExpired:
                result = None
            if result is None or result.returncode != 0:
                # Isolate a malformed/unsupported file instead of losing a batch.
                if len(batch) > 1:
                    middle = len(batch) // 2
                    left, left_errors = scan_batch(batch[:middle])
                    right, right_errors = scan_batch(batch[middle:])
                    return left + right, left_errors + right_errors
                reason = "Hadolint timed out" if result is None else result.stderr.strip()
                return [], [{"FilePath": name, "Error": reason} for name in originals[batch[0]]]
            try:
                findings = json.loads(result.stdout)
            except json.JSONDecodeError as error:
                raise RuntimeError("Invalid Hadolint JSON") from error
            if not isinstance(findings, list):
                raise RuntimeError("Expected Hadolint JSON array")
            batch_rows, batch_errors = [], []
            for finding in findings:
                code = finding["code"]
                for original_path in originals[finding["file"]]:
                    if code == "DL1000":
                        batch_errors.append({"FilePath": original_path, "Error": finding["message"],
                                             "Line": finding["line"]})
                        if selected is not None:
                            continue
                    if selected is not None and code not in selected:
                        raise RuntimeError(f"Hadolint returned unselected rule {code}")
                    batch_rows.append([original_path, defaults.get(code, finding["level"]), code,
                                       finding["line"], finding["column"], finding["message"]])
            return batch_rows, batch_errors

        unique_files = list(originals)
        batches = [unique_files[start:start + 512] for start in range(0, len(unique_files), 512)]

        def scan_or_resume(indexed_batch):
            index, batch = indexed_batch
            saved_path = checkpoint_root / f"batch-{index:05d}.json" if checkpoint_root else None
            if saved_path and saved_path.exists():
                saved = json.loads(saved_path.read_text(encoding="utf-8"))
                if saved["files"] != batch:
                    raise ValueError("Checkpoint batch does not match the archive")
                return saved["rows"], saved["errors"]
            batch_rows, batch_errors = scan_batch(batch)
            # Parser errors are stable; timeouts and process failures may be
            # transient, so those batches are retried on the next invocation.
            if saved_path and all("Line" in error for error in batch_errors):
                pending = saved_path.with_suffix(".tmp")
                pending.write_text(json.dumps({"files": batch, "rows": batch_rows,
                                               "errors": batch_errors}), encoding="utf-8")
                pending.replace(saved_path)
            return batch_rows, batch_errors

        if progress:
            progress("Scanning unique Dockerfiles", 0, len(unique_files))
        completed = 0
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for batch, (batch_rows, batch_errors) in zip(batches, pool.map(scan_or_resume, enumerate(batches))):
                rows.extend(batch_rows)
                errors.extend(batch_errors)
                completed += len(batch)
                if progress:
                    progress("Scanning unique Dockerfiles", completed, len(unique_files))
    failed_files = {error["FilePath"] for error in errors}
    frame = pd.DataFrame(rows, columns=RESULT_COLUMNS)
    frame.attrs.update(hadolint_version=CATALOG["version"], files_scanned=scanned,
                       unique_contents_scanned=len(unique_files), files_with_scan_errors=len(failed_files),
                       scan_errors=errors, archive=archive_path.name,
                       selected_rules=sorted(selected) if selected is not None else "ALL",
                       trusted_registries=list(trusted_registries))
    return frame


def generate_csv(results, output_path=OUTPUT_DIR / "scan_results.csv"):
    """Function 4: count findings per file/severity/rule and write the CSV."""
    summary = results.groupby(CSV_COLUMNS[:3], sort=True).size().reset_index(name="COUNT")
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    summary.to_csv(path, columns=CSV_COLUMNS, index=False, lineterminator="\n")
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", nargs="?", type=Path, default=TASK_DIR / "dockerfiles.zip")
    parser.add_argument("--names", type=Path, default=TASK2_DIR / "name_differences.txt")
    parser.add_argument("--requirements", type=Path, default=TASK2_DIR / "requirement_differences.txt")
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    parser.add_argument("--hadolint", help="Path to Hadolint 2.15.1")
    parser.add_argument("--workers", type=int, default=4, help="Parallel Hadolint batches (default: 4)")
    parser.add_argument("--checkpoint-dir", type=Path, default=TASK_DIR / ".cache" / "hadolint",
                        help="Save completed batches here for automatic resume")
    parser.add_argument("--trusted-registry", action="append", dest="registries",
                        help="Repeat for multiple registries; default: docker.io")
    args = parser.parse_args()

    def report_progress(phase, completed, total):
        print(f"{phase}: {completed:,}/{total:,}", file=sys.stderr, flush=True)

    try:
        rules = determine_rules(*load_text_files(args.names, args.requirements),
                                args.output_dir / "selected_rules.txt")
        results = execute_hadolint(args.archive, rules, args.hadolint, args.registries or ("docker.io",),
                                  args.workers, report_progress, args.checkpoint_dir)
        output = generate_csv(results, args.output_dir / "scan_results.csv")
        metadata = {key: value for key, value in results.attrs.items()
                    if key not in ("files_scanned", "scan_errors")}
        metadata["files_scanned"] = len(results.attrs["files_scanned"])
        metadata["findings"] = len(results)
        (args.output_dir / "scan_metadata.json").write_text(
            json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
        (args.output_dir / "scan_errors.json").write_text(
            json.dumps(results.attrs["scan_errors"], indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, zipfile.BadZipFile) as error:
        parser.exit(1, f"Error: {error}\n")
    print(f"Scanned {len(results.attrs['files_scanned'])} Dockerfiles; {len(results)} findings: {output}")
    if results.attrs["files_with_scan_errors"]:
        print(f"{results.attrs['files_with_scan_errors']} files had scan errors; see scan_errors.json")


if __name__ == "__main__":
    main()
