"""Small offline doubles, confined to tests; no production inference substitution."""
from types import SimpleNamespace
from unittest.mock import MagicMock
import sys

import pytest


class TokenRows(list):
    @property
    def shape(self):
        return (len(self), len(self[0]))


class TokenBatch(dict):
    def to(self, device):
        self.device = device
        return self


class ByteTokenizer:
    """UTF-8 tokens expose incorrect character-count and Unicode assumptions."""

    model_max_length = 10**30  # HF's unknown-length sentinel must be ignored.

    def __init__(self):
        self.calls = []
        self.decode_calls = []

    def encode(self, text, *, add_special_tokens):
        assert add_special_tokens is False
        return list(text.encode("utf-8"))

    def apply_chat_template(self, messages, **kwargs):
        self.calls.append((messages, kwargs))
        assert messages[0]["role"] == "user"
        assert kwargs["add_generation_prompt"] is True
        assert not kwargs.get("truncation")
        rendered = "<user>\n" + messages[0]["content"] + "\n<model>\n"
        if not kwargs["tokenize"]:
            return rendered
        ids = [1000] + list(rendered.encode("utf-8")) + [1001]
        if kwargs.get("return_dict"):
            assert kwargs["return_tensors"] == "pt"
            return TokenBatch(input_ids=TokenRows([ids]), attention_mask=TokenRows([[1] * len(ids)]))
        return ids

    def decode(self, tokens, *, skip_special_tokens):
        self.decode_calls.append(list(tokens))
        assert skip_special_tokens is True
        return bytes(token for token in tokens if token < 256).decode("utf-8")


@pytest.fixture
def tokenizer():
    return ByteTokenizer()


@pytest.fixture
def model_dependencies(monkeypatch, tokenizer):
    torch = SimpleNamespace(
        cuda=SimpleNamespace(is_available=MagicMock(return_value=False), is_bf16_supported=MagicMock(return_value=False)),
        backends=SimpleNamespace(mps=SimpleNamespace(is_available=MagicMock(return_value=False))),
        float32="float32", float16="float16", bfloat16="bfloat16",
        inference_mode=MagicMock(return_value=MagicMock()),
    )
    model = MagicMock()
    model.config = SimpleNamespace(max_position_embeddings=32768)
    model.generation_config = SimpleNamespace(eos_token_id=[999, 998])
    model.generate.side_effect = lambda **kwargs: [
        list(kwargs["input_ids"][0]) + list(b'{"elements":[]}') + [999]
    ]
    transformers = SimpleNamespace(
        AutoTokenizer=SimpleNamespace(from_pretrained=MagicMock(return_value=tokenizer)),
        AutoModelForCausalLM=SimpleNamespace(from_pretrained=MagicMock(return_value=model)),
        StoppingCriteriaList=list,
    )
    monkeypatch.setitem(sys.modules, "torch", torch)
    monkeypatch.setitem(sys.modules, "transformers", transformers)
    monkeypatch.setitem(sys.modules, "huggingface_hub", SimpleNamespace(
        snapshot_download=MagicMock(return_value="/test-cache/google-gemma-3-1b-it/snapshot"),
    ))
    return SimpleNamespace(torch=torch, transformers=transformers, model=model, tokenizer=tokenizer)
