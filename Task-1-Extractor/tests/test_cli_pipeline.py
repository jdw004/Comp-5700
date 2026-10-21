"""Full CLI flows: real temporary PDFs and outputs; mocked HF inference only."""
import json
import logging

import pymupdf
import pytest
import yaml

from src.task1.cli import main


REQUIREMENTS = ["1.1 Restrict daemon access.", "1.2 Audit daemon access."]
VALID = json.dumps({"elements": [
    {"name": "Docker daemon", "requirements": [REQUIREMENTS[0]]},
    {"name": " docker   daemon ", "requirements": REQUIREMENTS},
]})


@pytest.fixture
def pdf_pair(tmp_path):
    paths = []
    for name in ("docker-cis-v0.pdf", "docker-cis-v1.pdf"):
        path = tmp_path / name
        with pymupdf.open() as pdf:
            page = pdf.new_page()
            page.insert_text((72, 72), "1 Docker daemon\n" + "\n".join(REQUIREMENTS))
            pdf.save(path)
        paths.append(path)
    return paths


def responses(dependencies, values=None):
    sequence = iter(values) if values is not None else None

    def generate(**kwargs):
        value = next(sequence) if sequence is not None else VALID
        if isinstance(value, BaseException):
            raise value
        return [list(kwargs["input_ids"][0]) + list(value.encode("utf-8")) + [999]]

    dependencies.model.generate.side_effect = generate


def run_args(paths, output):
    return [*(str(path) for path in paths), "--output-dir", str(output)]


@pytest.mark.parametrize("same_document", [False, True])
def test_cli_extracts_merges_and_logs_both_inputs(
    pdf_pair, tmp_path, model_dependencies, capsys, caplog, same_document,
):
    responses(model_dependencies)
    paths = [pdf_pair[0], pdf_pair[0]] if same_document else pdf_pair
    output = tmp_path / "results"
    caplog.set_level(logging.INFO)
    assert main(run_args(paths, output)) == 0
    names = (["docker-cis-v0-input1-kdes.yaml", "docker-cis-v0-input2-kdes.yaml"]
             if same_document else ["docker-cis-v0-kdes.yaml", "docker-cis-v1-kdes.yaml"])
    assert sorted(path.name for path in output.glob("*.yaml")) == names
    for name in names:
        data = yaml.safe_load((output / name).read_text(encoding="utf-8"))
        assert list(data) == ["element1"]
        assert data["element1"] == {"name": "Docker daemon", "requirements": REQUIREMENTS}
    log = (output / "llm_outputs.txt").read_text(encoding="utf-8")
    assert log.count("LLM Name\n") == 6
    assert log.count(f"LLM Output\n{VALID}") == 6
    for strategy in ("zero-shot", "few-shot", "chain-of-thought"):
        assert log.count(f"Prompt Type\n{strategy}\n") == 2
        assert strategy in caplog.text
    for position in (1, 2):
        assert f"Input {position}/2" in caplog.text
    model_dependencies.transformers.AutoModelForCausalLM.from_pretrained.assert_called_once()
    model_dependencies.transformers.AutoTokenizer.from_pretrained.assert_called_once()
    assert model_dependencies.model.generate.call_count == 6
    summary = capsys.readouterr().out
    assert "Model invocations: 6; retries: 0" in summary
    assert summary.count("KDEs=1 | requirement associations=2") == 2
    assert "Tokens: input=" in summary
    assert str(output / "llm_outputs.txt") in summary
    assert all(str(output / name) in summary for name in names)


def test_cli_forwards_settings_through_real_wrapper(pdf_pair, tmp_path, model_dependencies):
    responses(model_dependencies)
    cache = tmp_path / "cache"
    output = tmp_path / "results"
    assert main(run_args(pdf_pair, output) + [
        "--device", "cpu", "--cache-dir", str(cache), "--local-files-only",
        "--max-input-tokens", "8192", "--max-new-tokens", "512",
        "--chunk-size-tokens", "70", "--overlap-tokens", "0", "--quiet",
    ]) == 0
    factory = model_dependencies.transformers.AutoModelForCausalLM.from_pretrained
    assert factory.call_args.kwargs["cache_dir"] == str(cache)
    assert factory.call_args.kwargs["local_files_only"] is True
    model_dependencies.model.to.assert_called_once_with("cpu")
    assert model_dependencies.model.generate.call_count > 6
    for call in model_dependencies.model.generate.call_args_list:
        assert call.kwargs["max_new_tokens"] == 512
        assert call.kwargs["do_sample"] is False
        assert len(call.kwargs["input_ids"][0]) <= 8192
    log = (output / "llm_outputs.txt").read_text()
    assert log.count("LLM Name\n") == model_dependencies.model.generate.call_count


@pytest.mark.parametrize("bad_response", ["", "not JSON", '{"elements": "wrong"}'])
def test_cli_persistent_invalid_response_retains_log_without_yaml(
    pdf_pair, tmp_path, model_dependencies, capsys, bad_response,
):
    responses(model_dependencies, [bad_response, bad_response])
    output = tmp_path / "results"
    assert main(run_args(pdf_pair, output)) == 1
    assert list(output.glob("*.yaml")) == []
    log = (output / "llm_outputs.txt").read_text()
    assert log.count("LLM Name\n") == 2
    assert "Attempt\n2\n\nRetry\nyes" in log
    assert log.count("Parsing Status\ninvalid") == 2
    captured = capsys.readouterr()
    assert "one retry" in captured.err
    assert "Retained LLM log:" in captured.err
    assert "completed" not in captured.out


def test_cli_retry_recovers_and_reports_statistics(pdf_pair, tmp_path, model_dependencies, capsys):
    responses(model_dependencies, ["broken", "```json\n" + VALID + "\n```"] + [VALID] * 5)
    output = tmp_path / "results"
    assert main(run_args(pdf_pair, output)) == 0
    assert "Model invocations: 7; retries: 1" in capsys.readouterr().out
    log = (output / "llm_outputs.txt").read_text()
    assert "LLM Output\nbroken" in log
    assert "Parsing Status\nvalid-recovered" in log


@pytest.mark.parametrize("contents", [b"", b"not a PDF", b"%PDF-1.7\ncorrupted"])
def test_cli_rejects_invalid_pdf_before_model_load(
    pdf_pair, tmp_path, model_dependencies, capsys, contents,
):
    pdf_pair[1].write_bytes(contents)
    output = tmp_path / "results"
    assert main(run_args(pdf_pair, output)) == 1
    model_dependencies.transformers.AutoTokenizer.from_pretrained.assert_not_called()
    assert not output.exists()
    captured = capsys.readouterr()
    assert "Input 2" in captured.err and str(pdf_pair[1]) in captured.err
    assert "completed" not in captured.out


def test_cli_reports_model_access_failure(pdf_pair, tmp_path, model_dependencies, capsys):
    model_dependencies.transformers.AutoTokenizer.from_pretrained.side_effect = OSError("gated")
    output = tmp_path / "results"
    assert main(run_args(pdf_pair, output)) == 1
    assert list(output.glob("*.yaml")) == []
    assert (output / "llm_outputs.txt").read_text() == ""
    captured = capsys.readouterr()
    assert "hf auth login" in captured.err
    assert "Retained invocation records: 0" in captured.err


def test_cli_empty_extractions_never_report_success(pdf_pair, tmp_path, model_dependencies, capsys):
    responses(model_dependencies, ['{"elements": []}'] * 6)
    output = tmp_path / "results"
    assert main(run_args(pdf_pair, output)) == 1
    assert list(output.glob("*.yaml")) == []
    assert (output / "llm_outputs.txt").read_text().count("LLM Name\n") == 6
    captured = capsys.readouterr()
    assert "no valid source-supported KDEs" in captured.err
    assert "completed" not in captured.out


@pytest.mark.parametrize("failure,exit_code", [(RuntimeError("device failure"), 1), (KeyboardInterrupt(), 130)])
def test_cli_generation_failure_preserves_prior_responses(
    pdf_pair, tmp_path, model_dependencies, capsys, failure, exit_code,
):
    responses(model_dependencies, [VALID, failure])
    output = tmp_path / "results"
    assert main(run_args(pdf_pair, output)) == exit_code
    assert list(output.glob("*.yaml")) == []
    log = (output / "llm_outputs.txt").read_text()
    assert f"LLM Output\n{VALID}" in log
    assert log.count("LLM Name\n") == 2
    captured = capsys.readouterr()
    assert "ERROR:" in captured.err
    assert "completed" not in captured.out


def test_cli_refuses_existing_outputs_before_loading_model(pdf_pair, tmp_path, model_dependencies, capsys):
    output = tmp_path / "results"
    output.mkdir()
    existing = output / "docker-cis-v0-kdes.yaml"
    existing.write_text("preserve me", encoding="utf-8")
    assert main(run_args(pdf_pair, output)) == 1
    assert existing.read_text() == "preserve me"
    model_dependencies.transformers.AutoTokenizer.from_pretrained.assert_not_called()
    assert "completed" not in capsys.readouterr().out


def test_cli_resume_after_interruption(pdf_pair, tmp_path, model_dependencies, capsys):
    output = tmp_path / 'resumable'
    responses(model_dependencies, [VALID, KeyboardInterrupt()])
    assert main(run_args(pdf_pair, output)) == 130
    first_log = (output / 'llm_outputs.txt').read_bytes()
    responses(model_dependencies)
    model_dependencies.model.generate.reset_mock()
    assert main(run_args(pdf_pair, output) + ['--resume']) == 0
    assert model_dependencies.model.generate.call_count == 5
    assert (output / 'llm_outputs.txt').read_bytes().startswith(first_log)
    assert len(list(output.glob('*.yaml'))) == 2
    assert 'Checkpoint:' in capsys.readouterr().out
