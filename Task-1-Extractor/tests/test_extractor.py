"""Orchestration tests use real wrapper/chunking code and mocked generation only."""
from dataclasses import replace
from datetime import datetime
import json
import logging
from pathlib import Path

import pytest
import yaml

from src.task1.extractor import ExtractionRunError, extract_kdes_with_gemma
from src.task1.model import GemmaModel, ModelConfig, count_prompt_tokens
from src.task1.prompts import BUILDERS, RETRY_SUFFIX
from src.task1.schemas import Document, ExtractionError, MODEL_ID, Page


VALID = json.dumps({"elements": [{"name": "Docker daemon", "requirements": [
    "1.1 Restrict Docker daemon access.", "1.2 Audit Docker daemon access."
]}]})


@pytest.fixture(autouse=True)
def isolated_working_directory(tmp_path, monkeypatch):
    """Integrated outputs must stay in temporary test folders."""
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def documents():
    text = "[Page 1]\n1.1 Restrict Docker daemon access.\n1.2 Audit Docker daemon access.\n"
    return [Document(f"source-{position}.pdf", Path(f"/fixtures/source-{position}.pdf"), text,
                     (Page(1, text, 0, len(text)),), position) for position in (1, 2)]


def set_responses(dependencies, responses=None, *, default=VALID):
    """Supply simulated decoded outputs through the mocked HF generation layer."""
    iterator = iter(responses) if responses is not None else None

    def generate(**kwargs):
        outcome = next(iterator) if iterator is not None else default
        if isinstance(outcome, Exception):
            raise outcome
        text, eos = outcome if isinstance(outcome, tuple) else (outcome, True)
        return [list(kwargs["input_ids"][0]) + list(text.encode("utf-8")) + ([999] if eos else [])]

    dependencies.model.generate.side_effect = generate


def test_all_three_strategies_on_both_documents_load_model_once(model_dependencies, documents, caplog):
    set_responses(model_dependencies)
    caplog.set_level(logging.INFO)
    result = extract_kdes_with_gemma(documents)
    assert result.complete and result.model_id == MODEL_ID
    assert len(result.documents) == 2 and len(result.records) == 6
    assert [(r.input_position, r.prompt_type, r.chunk_number) for r in result.records] == [
        (position, strategy, 1) for position in (1, 2) for strategy in BUILDERS
    ]
    for source, extracted in zip(documents, result.documents):
        assert extracted.document is source
        assert len(extracted.chunks) == 1
        assert len(extracted.extractions) == 3
        for extraction in extracted.extractions:
            assert extraction.elements[0].name == "Docker daemon"
            assert len(extraction.elements[0].requirements) == 2
            record = result.records[extraction.record_index]
            assert record.prompt == BUILDERS[extraction.prompt_type](source.filename, source.text)
            assert record.rendered_prompt == f"<user>\n{record.prompt}\n<model>\n"
            assert record.source_filename == source.filename
            assert record.response == VALID and record.status == "valid"
            assert record.attempt == 1 and record.total_chunks == 1
            assert record.pages == (1,) and record.finish_reason == "eos"
            assert record.input_tokens == count_prompt_tokens(model_dependencies.tokenizer, record.prompt)
            assert record.output_tokens == len(VALID.encode("utf-8")) + 1
            assert datetime.fromisoformat(record.timestamp).utcoffset().total_seconds() == 0
            assert f"Input {source.input_position}/2 ({source.filename}), {extraction.prompt_type}, chunk 1/1" in caplog.text
    model_dependencies.transformers.AutoTokenizer.from_pretrained.assert_called_once()
    model_dependencies.transformers.AutoModelForCausalLM.from_pretrained.assert_called_once()
    assert model_dependencies.model.generate.call_count == 6
    assert len(result.yaml_paths) == 2
    log = result.log_path.read_text(encoding="utf-8")
    assert log.count("LLM Name\n") == 6
    for record in result.records:
        assert f"Prompt Used\n{record.prompt}\n\nPrompt Type\n{record.prompt_type}" in log
        assert f"LLM Output\n{record.response}" in log
        assert f"Source PDF\n{record.source_filename}" in log


def test_every_chunk_is_executed_in_strategy_order(model_dependencies, documents):
    set_responses(model_dependencies)
    long_documents = []
    for document in documents:
        text = document.text * 8
        long_documents.append(replace(document, text=text, pages=(Page(1, text, 0, len(text)),)))
    result = extract_kdes_with_gemma(long_documents, chunk_size_tokens=140, overlap_tokens=15)
    expected = []
    for document in result.documents:
        assert len(document.chunks) > 1
        for strategy in BUILDERS:
            for number, chunk in enumerate(document.chunks, 1):
                expected.append((document.document.input_position, strategy, number))
                assert chunk.text == document.document.text[chunk.start:chunk.end]
        assert len(document.extractions) == 3 * len(document.chunks)
    assert [(r.input_position, r.prompt_type, r.chunk_number) for r in result.records] == expected
    assert model_dependencies.model.generate.call_count == len(expected)
    assert result.log_path.read_text().count("LLM Name\n") == len(expected)


def test_invalid_json_retries_once_and_keeps_both_raw_responses(model_dependencies, documents):
    set_responses(model_dependencies, ["{broken", VALID] + [VALID] * 5)
    result = extract_kdes_with_gemma(documents)
    assert len(result.records) == 7
    failed, retry = result.records[:2]
    assert failed.response == "{broken" and failed.status == "invalid"
    assert "Invalid JSON" in failed.error
    assert retry.response == VALID and retry.status == "valid"
    assert (failed.attempt, retry.attempt) == (1, 2)
    assert retry.prompt == failed.prompt + RETRY_SUFFIX
    assert retry.prompt_type == failed.prompt_type == "zero-shot"
    assert result.documents[0].extractions[0].record_index == 1
    assert model_dependencies.model.generate.call_count == 7
    log = result.log_path.read_text()
    assert "LLM Output\n{broken" in log
    assert "Attempt\n2\n\nRetry\nyes" in log
    assert log.count("LLM Name\n") == 7


def test_invalid_schema_also_triggers_model_retry(model_dependencies, documents):
    set_responses(model_dependencies, ['{"elements": [{"name": "Docker", "requirements": "wrong"}]}'] + [VALID] * 6)
    result = extract_kdes_with_gemma(documents)
    assert result.records[0].status == "invalid"
    assert "requirements" in result.records[0].error
    assert result.records[1].attempt == 2


def test_json_integer_limit_failure_gets_one_model_retry(model_dependencies, documents):
    # Python 3.11+ can raise plain ValueError while converting a JSON integer.
    # It is still an invalid extraction response and must follow the retry path.
    oversized_number = '{"elements":' + '1' * 5000 + '}'
    set_responses(model_dependencies, [oversized_number] + [VALID] * 6)
    result = extract_kdes_with_gemma(
        documents, model_config=ModelConfig(max_new_tokens=8192),
    )
    assert result.complete
    assert len(result.records) == 7
    assert result.records[0].status == "invalid"
    assert result.records[0].response == oversized_number
    assert result.records[1].status == "valid" and result.records[1].attempt == 2
    log = result.log_path.read_text()
    assert f"LLM Output\n{oversized_number}" in log
    assert log.count("LLM Name\n") == 7


def test_interrupted_generation_logs_final_status(model_dependencies, documents):
    model_dependencies.model.generate.side_effect = KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        extract_kdes_with_gemma(documents)
    log = Path("outputs/llm_outputs.txt").read_text()
    assert log.count("LLM Name\n") == 1
    assert "Parsing Status\ninterrupted" in log
    assert "Response Returned\nno" in log
    assert "Validation/Generation Error\nGeneration interrupted before a response was returned." in log
    assert "Parsing Status\npending" not in log
    assert not list(Path("outputs").glob("*.yaml"))


def test_fenced_output_is_recovered_without_model_retry(model_dependencies, documents):
    raw = "```json\n" + VALID + "\n```"
    set_responses(model_dependencies, default=raw)
    result = extract_kdes_with_gemma(documents)
    assert len(result.records) == 6
    assert all(r.status == "valid-recovered" and r.response == raw for r in result.records)
    assert all(r.recoveries == ("markdown-fence",) and r.attempt == 1 for r in result.records)


def test_persistent_failure_exposes_partial_results_and_every_attempt(model_dependencies, documents):
    set_responses(model_dependencies, [VALID, "broken", '{"elements": "wrong"}'])
    with pytest.raises(ExtractionRunError, match="one retry") as caught:
        extract_kdes_with_gemma(documents)
    error = caught.value
    assert "source-1.pdf" in str(error) and "few-shot" in str(error) and "chunk 1/1" in str(error)
    assert not error.partial_result.complete
    assert len(error.partial_result.documents) == 2
    assert len(error.partial_result.documents[0].extractions) == 1
    assert [r.status for r in error.records] == ["valid", "invalid", "invalid"]
    assert [r.response for r in error.records] == [VALID, "broken", '{"elements": "wrong"}']
    assert [r.attempt for r in error.records] == [1, 1, 2]
    assert model_dependencies.model.generate.call_count == 3
    log = error.partial_result.log_path.read_text()
    assert log.count("LLM Name\n") == 3
    assert "LLM Output\nbroken" in log
    assert "Parsing Status\ninvalid" in log
    assert list(Path("outputs").glob("*.yaml")) == []


def test_generation_failure_keeps_prior_records_without_faking_output_or_retry(model_dependencies, documents):
    set_responses(model_dependencies, [VALID, RuntimeError("device failure")])
    with pytest.raises(ExtractionRunError, match="inference failed") as caught:
        extract_kdes_with_gemma(documents)
    assert len(caught.value.records) == 2
    record = caught.value.records[-1]
    assert record.status == "generation-error" and record.response is None
    assert record.error and record.prompt_type == "few-shot"
    assert len(caught.value.partial_result.documents[0].extractions) == 1
    assert model_dependencies.model.generate.call_count == 2


def test_model_load_failure_has_no_fabricated_invocations(model_dependencies, documents):
    model_dependencies.transformers.AutoTokenizer.from_pretrained.side_effect = OSError("gated")
    with pytest.raises(ExtractionRunError, match="setup failed") as caught:
        extract_kdes_with_gemma(documents)
    assert caught.value.records == []
    assert not caught.value.partial_result.complete
    model_dependencies.model.generate.assert_not_called()
    assert caught.value.partial_result.log_path.read_bytes() == b""


def test_length_limited_output_is_retried_even_if_json_is_valid(model_dependencies, documents):
    short = json.dumps({"elements": [{"name": "Docker daemon", "requirements": ["1.1 Restrict Docker daemon access."]}]})
    set_responses(model_dependencies, [(VALID, False)] + [short] * 6)
    result = extract_kdes_with_gemma(documents, model_config=ModelConfig(max_new_tokens=len(VALID)))
    assert result.records[0].finish_reason == "length"
    assert result.records[0].status == "invalid"
    assert "token limit" in result.records[0].error
    assert result.records[1].attempt == 2
    assert len(result.records) == 7


def test_retries_fit_planned_budget_with_long_input(model_dependencies, documents):
    set_responses(model_dependencies, ["broken"] + [VALID] * 100)
    documents = [replace(d, text=d.text * 3, pages=()) for d in documents]
    runner = GemmaModel(ModelConfig(max_input_tokens=4096))
    result = extract_kdes_with_gemma(documents, model=runner, chunk_size_tokens=180, overlap_tokens=20)
    assert any(r.attempt == 2 for r in result.records)
    assert all(r.input_tokens <= runner.input_token_limit for r in result.records)


def test_same_document_twice_keeps_separate_input_positions(model_dependencies, documents):
    set_responses(model_dependencies)
    original = documents[0]
    result = extract_kdes_with_gemma([original, original])
    assert [d.document.input_position for d in result.documents] == [1, 2]
    assert all(d.document.filename == original.filename for d in result.documents)
    assert [r.input_position for r in result.records] == [1, 1, 1, 2, 2, 2]
    assert original.input_position == 1
    assert [path.name for path in result.yaml_paths] == ["source-1-input1-kdes.yaml", "source-1-input2-kdes.yaml"]
    assert len(set(result.yaml_paths)) == 2


def test_reuses_supplied_loaded_wrapper(model_dependencies, documents):
    set_responses(model_dependencies)
    runner = GemmaModel().load()
    extract_kdes_with_gemma(documents, model=runner)
    model_dependencies.transformers.AutoModelForCausalLM.from_pretrained.assert_called_once()


def test_empty_elements_remain_empty_without_substitution(model_dependencies, documents):
    with pytest.raises(ExtractionRunError, match="no valid source-supported KDEs") as caught:
        extract_kdes_with_gemma(documents)
    result = caught.value.partial_result
    assert not result.complete
    assert all(extraction.elements == () for doc in result.documents for extraction in doc.extractions)
    assert result.yaml_paths == []
    assert result.log_path.is_file()
    assert len(result.records) == 6
    assert list(Path("outputs").glob("*.yaml")) == []


def test_consolidation_and_outputs_retain_original_chunk_results(model_dependencies, documents, tmp_path, monkeypatch):
    element = json.loads(VALID)["elements"][0]
    element["requirements"] *= 2
    set_responses(model_dependencies, default=json.dumps({"elements": [element, element]}))
    monkeypatch.chdir(tmp_path)
    result = extract_kdes_with_gemma(documents)
    for document in result.documents:
        for extraction in document.extractions:
            assert len(extraction.elements) == 2
            assert len(extraction.elements[0].requirements) == 4
        assert len(document.elements) == 1
        assert len(document.elements[0].requirements) == 2
        assert document.yaml_path in result.yaml_paths
    assert {path.name for path in result.yaml_paths} == {"source-1-kdes.yaml", "source-2-kdes.yaml"}
    assert len(list((tmp_path / "outputs").glob("*.yaml"))) == 2
    assert result.log_path.is_file()
    for path in result.yaml_paths:
        value = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert list(value) == ["element1"]
        assert value["element1"] == element | {"requirements": element["requirements"][:2]}


@pytest.mark.parametrize("invalid", [None, [], ["one.pdf", "two.pdf"], "two paths", [1, 2], [None, None]])
def test_invalid_documents_rejected_before_loading(model_dependencies, invalid):
    with pytest.raises(ExtractionError):
        extract_kdes_with_gemma(invalid)
    model_dependencies.transformers.AutoTokenizer.from_pretrained.assert_not_called()


def test_wrong_count_and_empty_document_rejected_before_loading(model_dependencies, documents):
    for invalid in (documents[:1], documents + documents[:1], [replace(documents[0], text=" "), documents[1]]):
        with pytest.raises(ExtractionError):
            extract_kdes_with_gemma(invalid)
    model_dependencies.transformers.AutoTokenizer.from_pretrained.assert_not_called()


def test_conflicting_model_settings_rejected(model_dependencies, documents):
    with pytest.raises(ValueError, match="not both"):
        extract_kdes_with_gemma(documents, model=GemmaModel(), model_config=ModelConfig())
    model_dependencies.transformers.AutoTokenizer.from_pretrained.assert_not_called()


def test_invalid_chunk_options_rejected_before_loading(model_dependencies, documents):
    with pytest.raises(ValueError):
        extract_kdes_with_gemma(documents, chunk_size_tokens=0)
    with pytest.raises(ValueError):
        extract_kdes_with_gemma(documents, chunk_size_tokens=10, overlap_tokens=10)
    model_dependencies.transformers.AutoTokenizer.from_pretrained.assert_not_called()


def test_second_document_planning_failure_precedes_all_generation(model_dependencies, documents):
    documents[1] = replace(documents[1], filename="x" * 180 + ".pdf")
    budget = max(count_prompt_tokens(model_dependencies.tokenizer, builder(documents[0].filename, "") + RETRY_SUFFIX)
                 for builder in BUILDERS.values()) + 20
    with pytest.raises(ExtractionRunError, match="Input 2.*chunk planning failed") as caught:
        extract_kdes_with_gemma(documents, model_config=ModelConfig(max_input_tokens=budget))
    assert caught.value.records == []
    model_dependencies.model.generate.assert_not_called()


def test_public_extractor_import():
    from src.task1 import ExtractionRunError as public_error
    from src.task1 import extract_kdes_with_gemma as public_extractor

    assert public_extractor is extract_kdes_with_gemma
    assert public_error is ExtractionRunError


def test_consolidation_filters_unsupported_requirements_before_yaml(model_dependencies, documents):
    valid_element = json.loads(VALID)["elements"][0]
    valid_element["requirements"].append("Invented requirement absent from either PDF.")
    demonstration = {"name": "Example KDE", "requirements": ["DEMO-A.1 Restrict access to the Docker daemon socket."]}
    raw = json.dumps({"elements": [valid_element, demonstration]})
    set_responses(model_dependencies, default=raw)
    result = extract_kdes_with_gemma(documents)
    for document in result.documents:
        assert len(document.elements) == 1
        assert len(document.elements[0].requirements) == 2
        assert "Invented" not in document.yaml_path.read_text()
        assert "DEMO-A" not in document.yaml_path.read_text()
    # The log still contains exactly what the model returned, before filtering.
    assert "Invented requirement" in result.log_path.read_text()
    assert "DEMO-A" in result.log_path.read_text()


def test_second_document_without_supported_kdes_prevents_both_yamls(model_dependencies, documents):
    unsupported = json.dumps({"elements": [{"name": "Unsupported", "requirements": ["Invented text."]}]})
    set_responses(model_dependencies, [VALID] * 3 + [unsupported] * 3)
    with pytest.raises(ExtractionRunError, match="source-2.pdf.*no valid source-supported") as caught:
        extract_kdes_with_gemma(documents)
    result = caught.value.partial_result
    assert len(result.records) == 6
    assert result.yaml_paths == [] and not result.complete
    assert len(result.documents[0].elements) == 1
    assert result.documents[1].elements == ()
    assert result.log_path.is_file()
    assert list(Path("outputs").glob("*.yaml")) == []


def test_existing_yaml_is_rejected_before_model_load(model_dependencies, documents, tmp_path):
    output = tmp_path / "outputs"
    output.mkdir()
    existing = output / "source-1-kdes.yaml"
    existing.write_text("existing file", encoding="utf-8")
    with pytest.raises(ExtractionRunError, match="already exists") as caught:
        extract_kdes_with_gemma(documents)
    assert existing.read_text() == "existing file"
    assert caught.value.records == []
    model_dependencies.transformers.AutoTokenizer.from_pretrained.assert_not_called()


def test_configurable_output_directory(model_dependencies, documents, tmp_path):
    set_responses(model_dependencies)
    directory = tmp_path / "results" / "pair1"
    result = extract_kdes_with_gemma(documents, output_dir=directory)
    assert all(path.parent == directory for path in result.yaml_paths)
    assert result.log_path == directory / "llm_outputs.txt"
    assert not (tmp_path / "outputs").exists()


def test_log_failure_stops_run_and_preserves_record_in_memory(model_dependencies, documents, monkeypatch):
    from src.task1 import extractor
    from src.task1.outputs import OutputError

    set_responses(model_dependencies)
    real_writer = extractor.write_llm_outputs_log

    def fail_record(records, path):
        if records:
            raise OutputError("simulated log storage error")
        return real_writer(records, path)

    monkeypatch.setattr(extractor, "write_llm_outputs_log", fail_record)
    with pytest.raises(ExtractionRunError, match="log storage error") as caught:
        extract_kdes_with_gemma(documents)
    assert len(caught.value.records) == 1
    assert caught.value.records[0].response == VALID
    assert not caught.value.partial_result.complete
    assert caught.value.partial_result.yaml_paths == []
    assert model_dependencies.model.generate.call_count == 1


def test_yaml_failure_keeps_full_text_log(model_dependencies, documents, monkeypatch):
    from src.task1 import extractor
    from src.task1.outputs import OutputError

    set_responses(model_dependencies)

    def fail_yaml(*args, **kwargs):
        raise OutputError("simulated YAML write failure")

    monkeypatch.setattr(extractor, "write_kde_yaml_files", fail_yaml)
    with pytest.raises(ExtractionRunError, match="YAML write failure") as caught:
        extract_kdes_with_gemma(documents)
    result = caught.value.partial_result
    assert not result.complete and result.yaml_paths == []
    assert result.log_path.read_text().count("LLM Name\n") == 6


def test_invalid_output_filename_has_meaningful_error(model_dependencies, documents):
    documents[1] = replace(documents[1], filename="x" * 5000 + ".pdf")
    with pytest.raises(ExtractionRunError, match="Cannot inspect output destination"):
        extract_kdes_with_gemma(documents)
    model_dependencies.transformers.AutoTokenizer.from_pretrained.assert_not_called()


def test_resume_reuses_only_successful_calls(model_dependencies, documents):
    set_responses(model_dependencies, [VALID, VALID, RuntimeError('device failure')])
    with pytest.raises(ExtractionRunError):
        extract_kdes_with_gemma(documents)
    original = Path('outputs/llm_outputs.txt').read_bytes()
    model_dependencies.model.generate.reset_mock()
    set_responses(model_dependencies)
    result = extract_kdes_with_gemma(documents, resume=True)
    assert result.complete and len(result.yaml_paths) == 2
    assert model_dependencies.model.generate.call_count == 4
    assert len(result.records) == 7  # six successes plus original failed call
    assert result.log_path.read_bytes().startswith(original)
    assert len({e.record_index for d in result.documents for e in d.extractions}) == 6


def test_failed_chunk_splits_and_resumes_every_piece_without_losing_source(model_dependencies, documents):
    text = documents[0].text * 6
    sources = [replace(d, text=text, pages=(Page(1, text, 0, len(text)),)) for d in documents]
    config = ModelConfig(max_input_tokens=12288)
    set_responses(model_dependencies, ['bad JSON', 'bad JSON', VALID, RuntimeError('device failure')])
    with pytest.raises(ExtractionRunError):
        extract_kdes_with_gemma(sources, model_config=config, max_recommendations=16)
    original = Path('outputs/llm_outputs.txt').read_bytes()
    rows = [json.loads(line) for line in Path('outputs/task1-checkpoint.jsonl').read_text().splitlines()[1:]]
    assert [r['status'] for r in rows] == ['invalid', 'invalid', 'valid', 'generation-error']
    assert rows[2]['subchunk'] == '1' and rows[3]['subchunk'] == '2'
    set_responses(model_dependencies)
    result = extract_kdes_with_gemma(sources, model_config=config, max_recommendations=16, resume=True)
    assert result.complete and len(result.yaml_paths) == 2
    assert result.log_path.read_bytes().startswith(original)
    # Neither the failed parent nor the already completed child was regenerated.
    assert sum(r.subchunk == '1' for r in result.records) == 1
    assert sum(r.status == 'invalid' for r in result.records) == 2
    assert 'Subchunk\n1\n' in result.log_path.read_text()
    for doc in result.documents:
        for strategy in BUILDERS:
            end, parts = 0, []
            for item in doc.extractions:
                if item.prompt_type != strategy:
                    continue
                c = item.chunk
                assert c.start <= end < c.end
                parts.append(c.text[end-c.start:])
                end = c.end
            assert ''.join(parts) == doc.document.text


def test_failed_subchunks_do_not_publish_partial_yaml(model_dependencies, documents):
    text = documents[0].text * 6
    sources = [replace(d, text=text, pages=(Page(1, text, 0, len(text)),)) for d in documents]
    set_responses(model_dependencies, default='bad JSON')
    with pytest.raises(ExtractionRunError) as failure:
        extract_kdes_with_gemma(sources, model_config=ModelConfig(max_input_tokens=12288), max_recommendations=16)
    assert any(r.subchunk for r in failure.value.records)
    assert not list(Path('outputs').glob('*.yaml'))
    assert len(failure.value.records) < 20  # bounded subdivision, never an infinite retry loop


def test_resume_rejects_changed_prompts_or_inputs(model_dependencies, documents):
    set_responses(model_dependencies, [VALID, RuntimeError('device failure')])
    with pytest.raises(ExtractionRunError):
        extract_kdes_with_gemma(documents)
    documents[0] = replace(documents[0], text=documents[0].text + 'New source content.')
    with pytest.raises(ExtractionRunError, match='differ'):
        extract_kdes_with_gemma(documents, resume=True)


@pytest.mark.parametrize('policy_name', ['DECODING_VERSION', 'VALIDATION_VERSION'])
def test_resume_rejects_changed_decoding_or_quality_policy(model_dependencies, documents, monkeypatch, policy_name):
    from src.task1 import checkpoint

    set_responses(model_dependencies, [VALID, RuntimeError('device failure')])
    with pytest.raises(ExtractionRunError):
        extract_kdes_with_gemma(documents)
    original = Path('outputs/task1-checkpoint.jsonl').read_bytes()
    monkeypatch.setattr(checkpoint, policy_name, getattr(checkpoint, policy_name) + 1)
    model_dependencies.model.generate.reset_mock()
    with pytest.raises(ExtractionRunError, match='differ'):
        extract_kdes_with_gemma(documents, resume=True)
    model_dependencies.model.generate.assert_not_called()
    assert Path('outputs/task1-checkpoint.jsonl').read_bytes() == original


def test_resume_refuses_missing_or_modified_log(model_dependencies, documents):
    set_responses(model_dependencies, [VALID, RuntimeError('device failure')])
    with pytest.raises(ExtractionRunError):
        extract_kdes_with_gemma(documents)
    Path('outputs/llm_outputs.txt').write_text('changed log')
    with pytest.raises(ExtractionRunError, match='missing from the TEXT'):
        extract_kdes_with_gemma(documents, resume=True)


def test_resume_recovers_incomplete_last_checkpoint_line(model_dependencies, documents):
    set_responses(model_dependencies, [VALID, RuntimeError('device failure')])
    with pytest.raises(ExtractionRunError):
        extract_kdes_with_gemma(documents)
    with Path('outputs/task1-checkpoint.jsonl').open('ab') as stream:
        stream.write(b'{"partial":')
    set_responses(model_dependencies)
    result = extract_kdes_with_gemma(documents, resume=True)
    assert result.complete
    for line in result.checkpoint_path.read_text().splitlines():
        json.loads(line)


def test_checkpoint_requires_explicit_resume(model_dependencies, documents):
    set_responses(model_dependencies, [RuntimeError('device failure')])
    with pytest.raises(ExtractionRunError):
        extract_kdes_with_gemma(documents)
    with pytest.raises(ExtractionRunError, match='checkpoint'):
        extract_kdes_with_gemma(documents)


def test_repeated_output_retried_and_not_accepted(model_dependencies, documents):
    set_responses(model_dependencies)
    real_generate = model_dependencies.model.generate.side_effect
    first = True
    def looping(**kwargs):
        nonlocal first
        if first:
            first = False
            kwargs['stopping_criteria'][0].triggered = True
        return real_generate(**kwargs)
    model_dependencies.model.generate.side_effect = looping
    result = extract_kdes_with_gemma(documents)
    assert result.records[0].status == 'invalid'
    assert result.records[0].finish_reason == 'repetition'
    assert result.records[1].attempt == 2
    assert len(result.records) == 7


def test_missing_resume_checkpoint_fails_before_model_load(model_dependencies, documents):
    with pytest.raises(ExtractionRunError, match='No checkpoint'):
        extract_kdes_with_gemma(documents, resume=True)
    model_dependencies.transformers.AutoModelForCausalLM.from_pretrained.assert_not_called()


def test_checkpoint_write_failure_preserves_actual_log(model_dependencies, documents, monkeypatch):
    from src.task1.checkpoint import Checkpoint
    from src.task1.outputs import OutputError
    set_responses(model_dependencies)
    def fail(self, record):
        raise OutputError('checkpoint disk failure')
    monkeypatch.setattr(Checkpoint, 'append', fail)
    with pytest.raises(ExtractionRunError, match='checkpoint disk failure') as error:
        extract_kdes_with_gemma(documents)
    assert error.value.records[0].response == VALID
    assert VALID in Path('outputs/llm_outputs.txt').read_text()
    assert not list(Path('outputs').glob('*.yaml'))


def test_missing_bracket_recovery_retains_raw_model_response(model_dependencies, documents):
    broken = VALID[:-2]  # complete elements; missing the outer list/object closers
    set_responses(model_dependencies, [broken] + [VALID] * 5)
    result = extract_kdes_with_gemma(documents)
    assert result.complete and len(result.records) == 6
    assert result.records[0].response == broken
    assert result.records[0].status == 'valid-recovered'
    assert 'missing-closing-delimiters' in result.records[0].recoveries
    assert broken in result.log_path.read_text()


def test_quality_checks_remove_fragments_explanations_and_wrong_associations(model_dependencies, documents):
    ownership = '3.17 Ensure daemon.json file ownership is set to root:root (Manual)'
    explanation = 'This should return whether the configured root directory is a mount point.'
    text = ownership + '\n\nAudit:\n' + explanation
    documents = [replace(d, text=text, pages=()) for d in documents]
    bad_entries = [
        {'name': 'daemon.json ownership', 'requirements': ['root:root (Manual)']},
        {'name': 'daemon.json permissions', 'requirements': [ownership]},
        {'name': 'Root directory mount point', 'requirements': [explanation]},
    ]
    raw = json.dumps({'elements': bad_entries + [
        {'name': 'daemon.json ownership', 'requirements': [ownership]}
    ]})
    set_responses(model_dependencies, default=raw)
    result = extract_kdes_with_gemma(documents)
    for path in result.yaml_paths:
        data = yaml.safe_load(path.read_text())
        assert data == {'element1': {'name': 'daemon.json ownership', 'requirements': [ownership]}}
    assert all(r.response == raw for r in result.records)  # raw evidence is untouched


def test_only_quality_rejections_cannot_publish_success(model_dependencies, documents):
    text = '3.17 Ensure daemon.json ownership is set to root:root (Manual)'
    documents = [replace(d, text=text, pages=()) for d in documents]
    raw = json.dumps({'elements': [{'name': 'daemon.json ownership', 'requirements': ['root:root (Manual)']}]})
    set_responses(model_dependencies, default=raw)
    with pytest.raises(ExtractionRunError, match='no valid source-supported KDEs') as error:
        extract_kdes_with_gemma(documents)
    assert not error.value.partial_result.complete
    assert not list(Path('outputs').glob('*.yaml'))
    assert len(error.value.records) == 6


@pytest.mark.parametrize('same_document', [False, True])
def test_public_extractor_returns_dictionary_matching_each_yaml(model_dependencies, documents, same_document):
    set_responses(model_dependencies)
    if same_document:
        documents = [documents[0], documents[0]]
    result = extract_kdes_with_gemma(documents)
    assert isinstance(result, dict)
    assert list(result) == ['input1', 'input2']
    plain = result.to_dict()
    assert type(plain) is dict
    assert json.loads(json.dumps(result)) == plain
    for position, path in enumerate(result.yaml_paths, 1):
        key = f'input{position}'
        assert result[key] == yaml.safe_load(path.read_text())
        assert result.documents[position - 1].to_dict() == result[key]
        assert set(result[key]['element1']) == {'name', 'requirements'}
    # Detached snapshots and the two positions cannot share mutable requirement lists.
    plain['input1']['element1']['requirements'].clear()
    assert result['input1']['element1']['requirements']
    assert result['input2']['element1']['requirements']
    assert 'records' not in plain and len(result.records) == 6


def test_incomplete_run_cannot_expose_final_dictionary(model_dependencies, documents):
    set_responses(model_dependencies, ['invalid', 'invalid'])
    with pytest.raises(ExtractionRunError) as error:
        extract_kdes_with_gemma(documents)
    result = error.value.partial_result
    assert isinstance(result, dict) and result == {}
    with pytest.raises(ExtractionError, match='incomplete'):
        result.to_dict()


def test_resume_rejects_different_quality_policy(model_dependencies, documents, monkeypatch):
    from src.task1 import checkpoint
    set_responses(model_dependencies, [VALID, RuntimeError('device failure')])
    with pytest.raises(ExtractionRunError):
        extract_kdes_with_gemma(documents)
    monkeypatch.setattr(checkpoint, 'VALIDATION_VERSION', checkpoint.VALIDATION_VERSION + 1)
    with pytest.raises(ExtractionRunError, match='differ'):
        extract_kdes_with_gemma(documents, resume=True)


def test_small_failed_chunk_is_split_without_losing_source(model_dependencies, documents):
    text = documents[0].text * 3
    assert 128 < len(model_dependencies.tokenizer.encode(text, add_special_tokens=False)) <= 256
    sources = [replace(d, text=text, pages=(Page(1, text, 0, len(text)),)) for d in documents]
    set_responses(model_dependencies, ['bad JSON', 'bad JSON'] + [VALID] * 40)
    result = extract_kdes_with_gemma(sources, model_config=ModelConfig(max_input_tokens=12288),
                                    max_recommendations=16)
    assert result.complete
    assert sum(r.status == 'invalid' for r in result.records) == 2
    pieces = [e.chunk for e in result.documents[0].extractions
              if e.prompt_type == 'zero-shot']
    assert len(pieces) >= 2
    end, covered = 0, []
    for piece in pieces:
        assert piece.start <= end < piece.end
        covered.append(piece.text[end-piece.start:])
        end = piece.end
    assert ''.join(covered) == text
