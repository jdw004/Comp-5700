"""YAML round trips, output collisions, and verbatim TEXT invocation logs."""
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from src.task1 import outputs
from src.task1.outputs import OutputError, validate_yaml_schema, write_kde_yaml_files, write_llm_outputs_log
from src.task1.schemas import Document, Element, ExtractionRecord, MODEL_ID


@pytest.fixture
def documents():
    return [Document(f"docker-cis-v{position}.pdf", Path(f"/fixtures/v{position}.pdf"), "source", (), position + 1) for position in range(2)]


@pytest.fixture
def elements():
    return [
        (Element("Docker daemon", ("1.1 Restrict access.", "1.2 Enable audit logging.")), Element("Resource limits", ("2.1 Set a limit.",))),
        (Element("Container user", ("3.1 Use the configured user.",)),),
    ]


def test_two_yaml_files_have_exact_assignment_schema_and_no_metadata(tmp_path, documents, elements):
    paths = write_kde_yaml_files(documents, elements, tmp_path / "nested" / "outputs")
    assert [p.name for p in paths] == ["docker-cis-v0-kdes.yaml", "docker-cis-v1-kdes.yaml"]
    assert len(list(paths[0].parent.glob("*.yaml"))) == 2
    for path, group in zip(paths, elements):
        value = yaml.safe_load(path.read_text(encoding="utf-8"))
        validate_yaml_schema(value)
        assert value == {f"element{i}": {"name": e.name, "requirements": list(e.requirements)} for i, e in enumerate(group, 1)}


@pytest.mark.parametrize("name", ["docker-cis-v0.pdf", "DOCKER-CIS-V0.PDF"])
def test_duplicate_stems_get_distinct_position_suffixes(tmp_path, documents, elements, name):
    documents[1] = replace(documents[1], filename=name)
    paths = write_kde_yaml_files(documents, elements, tmp_path)
    assert paths[0].name == "docker-cis-v0-input1-kdes.yaml"
    assert paths[1].name == f"{Path(name).stem}-input2-kdes.yaml"
    assert paths[0] != paths[1]
    assert yaml.safe_load(paths[0].read_text()) != yaml.safe_load(paths[1].read_text())


def test_same_stem_from_different_directories_cannot_collide(tmp_path, documents, elements):
    documents = [replace(d, filename="same.pdf", path=Path(f"/folder{i}/same.pdf")) for i, d in enumerate(documents)]
    paths = write_kde_yaml_files(documents, elements, tmp_path)
    assert [p.name for p in paths] == ["same-input1-kdes.yaml", "same-input2-kdes.yaml"]


def test_utf8_and_yaml_special_strings_are_preserved(tmp_path, documents):
    requirements = ("true", "null", "001", "5.1 Set mode: 0600 # important", "6.1 Café\n  keep indents", "*not-an-alias")
    elements = [(Element("Café: settings", requirements),)] * 2
    for path in write_kde_yaml_files(documents, elements, tmp_path):
        assert yaml.safe_load(path.read_text(encoding="utf-8"))["element1"]["requirements"] == list(requirements)
        assert "Café" in path.read_text(encoding="utf-8")


def test_existing_files_are_not_overwritten(tmp_path, documents, elements):
    existing = tmp_path / "docker-cis-v0-kdes.yaml"
    existing.write_text("previous output", encoding="utf-8")
    with pytest.raises(OutputError, match="already exists"):
        write_kde_yaml_files(documents, elements, tmp_path)
    assert existing.read_text() == "previous output"
    assert not (tmp_path / "docker-cis-v1-kdes.yaml").exists()


def test_empty_second_collection_does_not_publish_first_yaml(tmp_path, documents, elements):
    with pytest.raises(OutputError, match="no valid source-supported KDEs"):
        write_kde_yaml_files(documents, [elements[0], ()], tmp_path)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("payload", [
    None, [], {}, {"metadata": "bad"}, {"element2": {"name": "valid", "requirements": ["r"]}},
    {"element1": {"name": "", "requirements": ["r"]}},
    {"element1": {"name": "valid", "requirements": "r"}},
    {"element1": {"name": "valid", "requirements": []}},
    {"element1": {"name": "valid", "requirements": [7]}},
    {"element1": {"name": "valid", "requirements": ["r"], "extra": "bad"}},
])
def test_broken_yaml_schema_rejected(payload):
    with pytest.raises(OutputError):
        validate_yaml_schema(payload)


def test_reloading_validation_failure_prevents_publication(tmp_path, documents, elements, monkeypatch):
    monkeypatch.setattr(outputs.yaml, "safe_load", lambda text: {"wrong": []})
    with pytest.raises(OutputError, match="YAML keys"):
        write_kde_yaml_files(documents, elements, tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_second_publish_failure_rolls_back_first_output(tmp_path, documents, elements, monkeypatch):
    real_link = outputs.os.link
    calls = 0

    def fail_second(source, destination):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("simulated disk failure")
        return real_link(source, destination)

    monkeypatch.setattr(outputs.os, "link", fail_second)
    with pytest.raises(OutputError, match="simulated disk failure"):
        write_kde_yaml_files(documents, elements, tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_concurrent_existing_file_is_preserved_during_rollback(tmp_path, documents, elements, monkeypatch):
    real_link = outputs.os.link
    calls = 0

    def concurrent_writer(source, destination):
        nonlocal calls
        calls += 1
        if calls == 2:
            destination.write_text("other writer", encoding="utf-8")
        return real_link(source, destination)

    monkeypatch.setattr(outputs.os, "link", concurrent_writer)
    with pytest.raises(OutputError):
        write_kde_yaml_files(documents, elements, tmp_path)
    assert not (tmp_path / "docker-cis-v0-kdes.yaml").exists()
    assert (tmp_path / "docker-cis-v1-kdes.yaml").read_text() == "other writer"


def record(**changes):
    value = ExtractionRecord(
        source_filename="source.pdf", input_position=1, chunk_number=1, total_chunks=2,
        attempt=1, prompt_type="zero-shot", prompt=" exact prompt\r\nwith spacing ",
        response='```json\n{"elements": []}\n```', status="valid-recovered",
        timestamp="2026-10-14T00:00:00+00:00", pages=(1, 2), recoveries=("markdown-fence",),
    )
    return replace(value, **changes)


def test_text_log_contains_exact_required_fields_and_every_record(tmp_path):
    records = [record(), record(source_filename="second.pdf", input_position=2, prompt_type="few-shot", attempt=2),
               record(prompt_type="chain-of-thought", chunk_number=2)]
    path = write_llm_outputs_log(records, tmp_path / "logs" / "llm_outputs.txt")
    raw = path.read_bytes()
    assert raw.count(b"LLM Name\n") == 3
    for item in records:
        assert f"LLM Name\n{MODEL_ID}\n".encode() in raw
        assert f"Prompt Used\n{item.prompt}\n\nPrompt Type\n{item.prompt_type}\n\nLLM Output\n{item.response}".encode() in raw
        assert f"Source PDF\n{item.source_filename}".encode() in raw
        assert f"Chunk\n{item.chunk_number}/{item.total_chunks}".encode() in raw
    assert b"Retry\nyes" in raw and b"Attempt\n2" in raw
    assert b"Parsing Status\nvalid-recovered" in raw


def test_repeated_log_calls_append_instead_of_overwriting(tmp_path):
    path = tmp_path / "llm_outputs.txt"
    write_llm_outputs_log([record(response="first output")], path)
    original = path.read_bytes()
    write_llm_outputs_log([record(response="second output")], path)
    assert path.read_bytes().startswith(original)
    assert path.read_text().count("LLM Name\n") == 2
    assert "second output" in path.read_text()


@pytest.mark.parametrize("strategy", ["zero-shot", "few-shot", "chain-of-thought"])
def test_text_labels_match_assignment_literally(tmp_path, strategy):
    item = record(prompt_type=strategy, prompt="Exact prompt", response="Exact response")
    path = write_llm_outputs_log([item], tmp_path / "llm_outputs.txt")
    required_fields = path.read_bytes().split(b"\n\nSource PDF\n", 1)[0]
    assert required_fields == (
        b"=" * 72 + b"\n"
        b"LLM Name\ngoogle/gemma-3-1b-it\n\n"
        b"Prompt Used\nExact prompt\n\n"
        b"Prompt Type\n" + strategy.encode("utf-8") + b"\n\n"
        b"LLM Output\nExact response"
    )


def test_model_error_has_no_fabricated_response_in_log(tmp_path):
    path = write_llm_outputs_log([record(response=None, status="generation-error", error="device error")], tmp_path / "log.txt")
    text = path.read_text()
    assert "LLM Output\n\n\nSource PDF" in text
    assert "Response Returned\nno" in text
    assert "Validation/Generation Error\ndevice error" in text
    assert "None" not in text


def test_empty_batch_creates_empty_log_without_fake_invocations(tmp_path):
    path = write_llm_outputs_log([], tmp_path / "log.txt")
    assert path.read_bytes() == b""


def test_log_write_errors_are_actionable(tmp_path):
    directory = tmp_path / "directory.txt"
    directory.mkdir()
    with pytest.raises(OutputError, match="Could not write LLM output log"):
        write_llm_outputs_log([record()], directory)


def test_public_logging_function():
    from src.task1 import write_llm_outputs_log as public_function
    assert public_function is write_llm_outputs_log
