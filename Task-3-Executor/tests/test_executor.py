import json
from pathlib import Path
import subprocess
import zipfile

import pandas as pd
import pytest

from executor import (
    CSV_COLUMNS, NAME_SENTINEL, NO_DIFFERENCES, REQUIREMENT_SENTINEL,
    RESULT_COLUMNS, determine_rules, execute_hadolint, generate_csv, load_text_files,
)


def test_load_text_files(tmp_path):
    first, second = tmp_path / "names.txt", tmp_path / "requirements.txt"
    first.write_text("Secrets\n", encoding="utf-8-sig")
    second.write_text("Secrets,Do not store secrets in Dockerfiles.\n", encoding="utf-8")
    assert load_text_files(first, second) == (
        "Secrets\n", "Secrets,Do not store secrets in Dockerfiles.\n")
    # The no-argument form automatically locates the actual Task-2 deliverables.
    assert all(load_text_files())
    with pytest.raises(FileNotFoundError):
        load_text_files(tmp_path / "missing.txt", second)


def test_determine_rules(tmp_path):
    path = tmp_path / "rules.txt"
    determine_rules(NAME_SENTINEL, REQUIREMENT_SENTINEL, path)
    assert path.read_text() == NO_DIFFERENCES + "\n"
    determine_rules("Secrets\nDocker Daemon User\nuser=root\n",
                    "Update instructions,4.7 Do not use standalone updates\n"
                    "Containers base images,4.2 Use trusted base images\n"
                    "Secrets,4.10 No secrets in Dockerfiles\n", path)
    assert path.read_text().splitlines() == ["DL3009", "DL3026", "DL3064"]
    audit = json.loads(path.with_suffix(".mapping.json").read_text())
    assert [row["difference"] for row in audit["differences"] if not row["rules"]] == [
        "Docker Daemon User", "user=root"]
    # Either report alone can select rules.
    determine_rules(NAME_SENTINEL, "Secrets,No secrets\n", path)
    assert path.read_text() == "DL3064\n"
    for names, requirements in [("", REQUIREMENT_SENTINEL), ("Auditing", REQUIREMENT_SENTINEL)]:
        with pytest.raises(ValueError):
            determine_rules(names, requirements, path)


def test_execute_hadolint(tmp_path, monkeypatch):
    archive, rules = tmp_path / "dockerfiles.zip", tmp_path / "rules.txt"
    with zipfile.ZipFile(archive, "w") as output:
        output.writestr("project/Dockerfile", "FROM ubuntu\nENV APP_SECRET=example\n")
        output.writestr("copy/Dockerfile", "FROM ubuntu\nENV APP_SECRET=example\n")
        output.writestr("other/Dockerfile.prod", "FROM scratch\n")
        output.writestr("broken/Dockerfile", "FROM\n")
        output.writestr("unsupported/Dockerfile", "TOOL_ERROR\n")
        output.writestr("__MACOSX/._Dockerfile", "metadata")
        output.writestr("README.txt", "not a Dockerfile")
    configs = []
    temporary_folders = []
    monkeypatch.setenv("HADOLINT_OVERRIDE_ERROR", "DL3064")

    def fake_run(command, **kwargs):
        assert not any(key.startswith("HADOLINT_") for key in kwargs["env"])
        if command[-1] == "--version":
            return subprocess.CompletedProcess(command, 0, "Haskell Dockerfile Linter 2.15.1\n")
        assert "--no-fail" in command and "--disable-ignore-pragma" in command
        config = json.loads(Path(command[command.index("--config") + 1]).read_text())
        configs.append(config)
        temporary_folders.append(Path(kwargs["cwd"]))
        findings = []
        for filename in command[command.index("--disable-ignore-pragma") + 1:]:
            content = (Path(kwargs["cwd"]) / filename).read_text()
            if content == "TOOL_ERROR\n":
                return subprocess.CompletedProcess(command, 2, "", "Unsupported input")
            if content == "FROM\n":
                findings.append({"code": "DL1000", "level": "error", "line": 1,
                                 "column": 1, "message": "Invalid FROM", "file": filename})
            if "APP_SECRET" in content:
                findings.append({"code": "DL3064", "level": "warning", "line": 2,
                                 "column": 1, "message": "Sensitive data", "file": filename})
                if "DL3006" not in config["ignored"]:
                    findings.append({"code": "DL3006", "level": "warning", "line": 1,
                                     "column": 1, "message": "Pin base image", "file": filename})
        return subprocess.CompletedProcess(command, 0, json.dumps(findings), "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    rules.write_text("DL3064\n")
    selected = execute_hadolint(archive, rules, hadolint="hadolint")
    assert isinstance(selected, pd.DataFrame)
    assert selected["RULEID"].tolist() == ["DL3064", "DL3064"]
    assert selected["FilePath"].tolist() == ["copy/Dockerfile", "project/Dockerfile"]
    assert len(selected.attrs["files_scanned"]) == 5
    assert selected.attrs["unique_contents_scanned"] == 4
    assert selected.attrs["files_with_scan_errors"] == 2
    assert {error["FilePath"] for error in selected.attrs["scan_errors"]} == {
        "broken/Dockerfile", "unsupported/Dockerfile"}
    assert all(not path.exists() for path in temporary_folders)
    assert "DL3006" in configs[0]["ignored"] and "SC2086" in configs[0]["ignored"]
    assert "DL3065" in configs[0]["ignored"]  # Emitted but absent from the README catalog.
    assert "DL3064" not in configs[0]["ignored"]
    rules.write_text(NO_DIFFERENCES + "\n")
    all_rules = execute_hadolint(archive, rules, hadolint="hadolint")
    assert set(all_rules["RULEID"]) == {"DL1000", "DL3064", "DL3006"}
    assert configs[-1]["ignored"] == []
    assert "DL3057" in configs[-1]["override"]["warning"]
    rules.write_text("")
    with pytest.raises(ValueError):
        execute_hadolint(archive, rules, hadolint="hadolint")

    # A completed batch is reused, but changing rules or input invalidates it.
    with zipfile.ZipFile(archive, "w") as output:
        output.writestr("Dockerfile", "FROM ubuntu\nENV APP_SECRET=example\n")
    rules.write_text("DL3064\n")
    cache = tmp_path / "checkpoints"
    first = execute_hadolint(archive, rules, hadolint="hadolint", checkpoint_dir=cache)
    calls = len(configs)
    resumed = execute_hadolint(archive, rules, hadolint="hadolint", checkpoint_dir=cache)
    pd.testing.assert_frame_equal(first, resumed)
    assert len(configs) == calls
    rules.write_text(NO_DIFFERENCES)
    execute_hadolint(archive, rules, hadolint="hadolint", checkpoint_dir=cache)
    assert len(configs) == calls + 1
    with zipfile.ZipFile(archive, "w") as output:
        output.writestr("Dockerfile", "FROM scratch\n")
    execute_hadolint(archive, rules, hadolint="hadolint", checkpoint_dir=cache)
    assert len(configs) == calls + 2

    rules.write_text(NO_DIFFERENCES)
    with zipfile.ZipFile(archive, "w") as output:
        output.writestr("../Dockerfile", "FROM scratch\n")
    with pytest.raises(ValueError, match="Unsafe archive path"):
        execute_hadolint(archive, rules, hadolint="hadolint")


def test_generate_csv(tmp_path):
    results = pd.DataFrame([
        ["folder,one/Dockerfile", "warning", "DL3064", 2, 1, "Secret"],
        ["folder,one/Dockerfile", "warning", "DL3064", 3, 1, "Secret"],
        ["other/Dockerfile", "error", "DL3026", 1, 1, "Registry"],
    ], columns=RESULT_COLUMNS)
    path = generate_csv(results, tmp_path / "out" / "results.csv")
    table = pd.read_csv(path)
    assert table.columns.tolist() == CSV_COLUMNS
    assert table.to_dict("records") == [
        {"FilePath": "folder,one/Dockerfile", "DefaultSeverity": "warning", "RULEID": "DL3064", "COUNT": 2},
        {"FilePath": "other/Dockerfile", "DefaultSeverity": "error", "RULEID": "DL3026", "COUNT": 1},
    ]
    generate_csv(pd.DataFrame(columns=RESULT_COLUMNS), path)
    assert path.read_text() == "FilePath,DefaultSeverity,RULEID,COUNT\n"
