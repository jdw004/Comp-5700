"""Verify wrapper contracts without installing frameworks or downloading weights."""
import sys

import pytest

from src.task1.model import GemmaModel, ModelConfig, ModelError, count_prompt_tokens
from src.task1.schemas import MODEL_ID


def test_lazy_loading_reuses_one_model_and_decodes_only_response(model_dependencies):
    deps = model_dependencies
    runner = GemmaModel()
    deps.transformers.AutoModelForCausalLM.from_pretrained.assert_not_called()
    assert runner.load() is runner
    assert runner.load() is runner
    for prompt in ("First document", "Second document"):
        result = runner.generate(prompt)
        assert result.text == '{"elements":[]}'
        assert result.prompt == prompt
        assert result.rendered_prompt == f"<user>\n{prompt}\n<model>\n"
        assert result.input_tokens == count_prompt_tokens(deps.tokenizer, prompt)
        assert result.output_tokens == len(b'{"elements":[]}') + 1
        assert result.finish_reason == "eos"
    deps.transformers.AutoTokenizer.from_pretrained.assert_called_once()
    deps.transformers.AutoModelForCausalLM.from_pretrained.assert_called_once()
    assert deps.transformers.AutoModelForCausalLM.from_pretrained.call_args.args == (MODEL_ID,)
    deps.model.eval.assert_called_once()
    deps.model.to.assert_called_once_with("cpu")
    assert deps.torch.inference_mode.call_count == 2
    assert deps.torch.inference_mode.return_value.__enter__.call_count == 2
    assert deps.tokenizer.decode_calls == [list(b'{"elements":[]}') + [999]] * 2
    for invocation in deps.model.generate.call_args_list:
        assert invocation.kwargs["do_sample"] is False
        assert invocation.kwargs["num_beams"] == 1
        assert invocation.kwargs["max_new_tokens"] == 1024
        assert "attention_mask" in invocation.kwargs
        assert invocation.kwargs["return_dict_in_generate"] is False


@pytest.mark.parametrize("requested,cuda,mps,bf16,expected,dtype", [
    ("auto", True, True, True, "cuda", "bfloat16"),
    ("auto", True, False, False, "cuda", "float16"),
    ("auto", False, True, False, "mps", "float32"),
    ("auto", False, False, False, "cpu", "float32"),
    ("cpu", True, True, True, "cpu", "float32"),
    ("cuda", True, False, False, "cuda", "float16"),
    ("mps", False, True, False, "mps", "float32"),
])
def test_device_and_dtype_selection(model_dependencies, requested, cuda, mps, bf16, expected, dtype):
    deps = model_dependencies
    deps.torch.cuda.is_available.return_value = cuda
    deps.torch.cuda.is_bf16_supported.return_value = bf16
    deps.torch.backends.mps.is_available.return_value = mps
    runner = GemmaModel(ModelConfig(device=requested)).load()
    assert runner.device == expected
    deps.model.to.assert_called_once_with(expected)
    assert deps.transformers.AutoModelForCausalLM.from_pretrained.call_args.kwargs["torch_dtype"] == dtype


@pytest.mark.parametrize("device", ["cuda", "mps"])
def test_unavailable_device_fails_before_download(model_dependencies, device):
    with pytest.raises(ModelError, match="unavailable"):
        GemmaModel(ModelConfig(device=device)).load()
    model_dependencies.transformers.AutoTokenizer.from_pretrained.assert_not_called()


def test_cache_and_offline_settings_forwarded_without_tokens(model_dependencies, tmp_path):
    runner = GemmaModel(ModelConfig(cache_dir=tmp_path, local_files_only=True)).load()
    for factory in (model_dependencies.transformers.AutoTokenizer, model_dependencies.transformers.AutoModelForCausalLM):
        kwargs = factory.from_pretrained.call_args.kwargs
        assert kwargs["cache_dir"] == str(tmp_path)
        assert kwargs["local_files_only"] is True
        assert kwargs["trust_remote_code"] is False
        assert "token" not in kwargs
    assert runner.context_window == 32768


@pytest.mark.parametrize("stage", ["AutoTokenizer", "AutoModelForCausalLM"])
@pytest.mark.parametrize("failure", [OSError("401 secret-token"), RuntimeError("memory"), ValueError("bad config")])
def test_failed_loading_is_actionable_and_does_not_cache_partial_state(model_dependencies, stage, failure):
    factory = getattr(model_dependencies.transformers, stage).from_pretrained
    factory.side_effect = failure
    runner = GemmaModel()
    with pytest.raises(ModelError) as caught:
        runner.load()
    message = str(caught.value)
    assert "accept the license" in message and "hf auth login" in message
    assert "network" in message and "cache" in message
    assert "secret-token" not in message
    factory.side_effect = None
    assert runner.load() is runner
    assert factory.call_count == 2


def test_missing_frameworks_produce_setup_instructions(monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", None)
    with pytest.raises(ModelError, match="pip install -r requirements.txt"):
        GemmaModel().load()


@pytest.mark.parametrize("kwargs", [
    {"model_id": "google/gemma-3-1b"}, {"device": "tpu"},
    {"max_input_tokens": 0}, {"max_new_tokens": -1},
    {"max_new_tokens": True}, {"max_input_tokens": 1.5},
])
def test_invalid_config_rejected(kwargs):
    with pytest.raises(ValueError):
        ModelConfig(**kwargs)


def test_context_reserves_output_and_rejects_input_without_truncation(model_dependencies):
    model_dependencies.model.config.max_position_embeddings = 100
    runner = GemmaModel(ModelConfig(max_input_tokens=100, max_new_tokens=30))
    assert runner.input_token_limit == 70
    prompt = "x" * 80
    with pytest.raises(ModelError, match="input was not truncated"):
        runner.generate(prompt)
    model_dependencies.model.generate.assert_not_called()


def test_output_override_rechecks_context(model_dependencies):
    model_dependencies.model.config.max_position_embeddings = 100
    runner = GemmaModel(ModelConfig(max_input_tokens=80, max_new_tokens=20))
    runner.generate("short", max_new_tokens=10)
    assert model_dependencies.model.generate.call_args.kwargs["max_new_tokens"] == 10
    with pytest.raises(ModelError, match="input budget"):
        runner.generate("short", max_new_tokens=90)
    with pytest.raises(ModelError, match="no room"):
        runner.generate("short", max_new_tokens=100)


def test_respects_finite_tokenizer_context(model_dependencies):
    model_dependencies.tokenizer.model_max_length = 2048
    runner = GemmaModel(ModelConfig(max_new_tokens=512))
    assert runner.context_window == 2048
    assert runner.input_token_limit == 1536


@pytest.mark.parametrize("context", [None, 0, True])
def test_invalid_checkpoint_context_rejected(model_dependencies, context):
    model_dependencies.model.config.max_position_embeddings = context
    with pytest.raises(ModelError, match="max_position_embeddings"):
        GemmaModel().load()


def test_invalid_output_reservation_rejected(model_dependencies):
    model_dependencies.model.config.max_position_embeddings = 1024
    with pytest.raises(ModelError, match="max_new_tokens must be less"):
        GemmaModel().load()


def test_length_limited_response_is_explicit(model_dependencies, caplog):
    model_dependencies.model.generate.side_effect = lambda **kwargs: [list(kwargs["input_ids"][0]) + [65] * 3]
    result = GemmaModel().generate("source", max_new_tokens=3)
    assert result.text == "AAA"
    assert result.finish_reason == "length"
    assert "response may be incomplete" in caplog.text


def test_eos_at_limit_is_completed_response(model_dependencies):
    model_dependencies.model.generate.side_effect = lambda **kwargs: [list(kwargs["input_ids"][0]) + [65, 998]]
    assert GemmaModel().generate("source", max_new_tokens=2).finish_reason == "eos"


def test_inference_failure_has_no_fallback_response(model_dependencies):
    model_dependencies.model.generate.side_effect = RuntimeError("device memory exhausted")
    with pytest.raises(ModelError, match="No replacement response"):
        GemmaModel().generate("source")


@pytest.mark.parametrize("prompt", ["", " \n"])
def test_empty_prompt_rejected_before_loading(model_dependencies, prompt):
    with pytest.raises(ValueError, match="must not be empty"):
        GemmaModel().generate(prompt)
    model_dependencies.transformers.AutoTokenizer.from_pretrained.assert_not_called()


def test_repetition_guard_only_checks_generated_tokens():
    from src.task1.model import RepetitionGuard
    loop = list(range(16)) * 3
    assert not RepetitionGuard(len(loop))([loop + list(range(48))])
    assert RepetitionGuard(0)([loop])
    assert not RepetitionGuard(0)([list(range(48))])


def test_offline_model_loading_uses_cached_snapshot(model_dependencies):
    import sys
    model = GemmaModel(ModelConfig(local_files_only=True))
    model.load()
    hub = sys.modules['huggingface_hub']
    hub.snapshot_download.assert_called_once_with('google/gemma-3-1b-it', cache_dir=None, local_files_only=True)
    source = model_dependencies.transformers.AutoTokenizer.from_pretrained.call_args.args[0]
    assert source == hub.snapshot_download.return_value
    assert model_dependencies.transformers.AutoModelForCausalLM.from_pretrained.call_args.args[0] == source


@pytest.mark.parametrize('penalty', [True, 0.9, 2.1, float('nan'), '1.05'])
def test_invalid_repetition_penalty(penalty):
    with pytest.raises(ValueError, match='repetition_penalty'):
        ModelConfig(repetition_penalty=penalty)


def test_json_constraints_share_vocabulary_cache_but_not_invocation_state(model_dependencies):
    runner = GemmaModel()
    runner.generate('first source')
    first = model_dependencies.model.generate.call_args.kwargs['logits_processor'][0]
    runner.generate('second source')
    second = model_dependencies.model.generate.call_args.kwargs['logits_processor'][0]
    assert first is not second
    assert first.grammar is second.grammar


def test_generic_text_inference_can_disable_task1_json_constraint(model_dependencies):
    GemmaModel(ModelConfig(constrain_json=False)).generate('text prompt')
    assert model_dependencies.model.generate.call_args.kwargs['logits_processor'] == []


@pytest.mark.parametrize('value', ['true', 1, None])
def test_invalid_json_constraint_setting(value):
    with pytest.raises(ValueError, match='constrain_json'):
        ModelConfig(constrain_json=value)
