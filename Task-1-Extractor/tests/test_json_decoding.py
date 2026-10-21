"""Offline structural decoding tests; no weights or external tokenizer needed."""
import json

import pytest

from src.task1.json_decoding import START, DONE, JsonTokenGrammar, advance
from src.task1.parsing import parse_model_response


@pytest.mark.parametrize('data', [
    {'elements': []},
    {'elements': [{'name': 'Audit logs', 'requirements': ['1.1 Retain audit logs for seven days.']}]},
    {'elements': [{'name': '/etc/docker/daemon.json', 'requirements': ['Set "log-level" to "info".', 'Keep paths C:\\logs secure.']},
                  {'name': 'café', 'requirements': ['Protect café logs.']}]},
])
@pytest.mark.parametrize('ascii_only', [False, True])
def test_schema_accepts_entire_response_and_every_incremental_prefix(data, ascii_only):
    text = json.dumps(data, ensure_ascii=ascii_only, indent=2)
    assert advance(START, text) == DONE
    state = START
    for char in text:
        state = advance(state, char)
        assert state is not None
    assert state == DONE
    assert parse_model_response(text).elements is not None


@pytest.mark.parametrize('text', [
    '```json', '[', '{"other":', '{"elem ents":',
    '{"elements":["quoted requirement"]}',
    '{"elements":[{"name":"Docker daemon"}]}',
    '{"elements":[{"name":"Docker daemon","requirements":"text"}]}',
    '{"elements":[{"name":"Docker daemon","requirements":[]}]}',
    '{"elements":[{"name":"","requirements":["text"]}]}',
    '{"elements":[{"name":"   ","requirements":["text"]}]}',
    '{"elements":[{"name":"Docker daemon","requirements":[""]}]}',
    '{"elements":[{"name":"Docker daemon","requirements":[123]}]}',
    '{"elements":[{"name":"Docker daemon","requirements":["text"],"extra":0}]}',
    '{"elements":[],}', '{"elements":[]}prose',
    '{"elements":[{"name":"bad\nname',
    '{"elements":[{"name":"bad\\q',
    '{"elements":[{"name":"bad\\u00z',
])
def test_invalid_json_or_schema_prefix_is_not_allowed(text):
    assert advance(START, text) is None


def test_partial_response_is_not_silently_completed():
    prefix = '{"elements":[{"name":"Docker daemon","requirements":["Set '
    state = advance(START, prefix)
    assert state is not None and state != DONE


def test_unicode_escape_can_cross_token_boundaries():
    state = advance(START, '{"elements":[{"name":"caf\\u')
    for piece in ['0', '0e', '9', '","requirements":["Protect logs."]}]}']:
        state = advance(state, piece)
        assert state is not None
    assert state == DONE


class PieceTokenizer:
    all_special_ids = [0, 1]
    pieces = ['<eos>', '<bos>', '{', '"elements"', ':[', ']', '}', '"wrong"',
              '{"name":"', 'auditing', '","requirements":["', 'Protect logs.', '"]}',
              '▁', '<0xE2>', 'café', '\\u00e9']

    def get_vocab(self):
        return {token: i for i, token in enumerate(self.pieces)}

    def convert_ids_to_tokens(self, i):
        return self.pieces[i]

    def convert_tokens_to_string(self, pieces):
        return ''.join(pieces).replace('▁', ' ')


def test_token_constraints_allow_schema_but_not_strings_as_elements_or_early_eos():
    grammar = JsonTokenGrammar(PieceTokenizer(), [0])
    assert 0 not in grammar.allowed_ids(START)
    state = advance(START, '{"elements":[')
    allowed = grammar.allowed_ids(state)
    assert 8 in allowed and 5 in allowed  # element object or empty array
    assert 7 not in allowed  # quoted strings cannot be elements
    assert grammar.allowed_ids(state) is allowed
    assert grammar.allowed_ids(DONE) == (0,)
    name = advance(START, '{"elements":[{"name":"')
    assert 15 in grammar.allowed_ids(name)  # native Unicode token
    assert 16 in grammar.allowed_ids(name)  # Unicode escape
    assert 14 not in grammar.allowed_ids(name)  # incomplete UTF-8 fallback byte
    assert grammar.pieces[13] == ' '  # word-boundary spaces survive decoding


@pytest.mark.parametrize('ids', [[], [None], [-1], [True]])
def test_invalid_eos_configuration_is_rejected(ids):
    with pytest.raises(ValueError, match='end-of-sequence'):
        JsonTokenGrammar(PieceTokenizer(), ids)


def test_processor_masks_bad_structure_preserves_value_logits_and_only_finishes_at_root():
    import torch

    grammar = JsonTokenGrammar(PieceTokenizer(), [0])
    processor = grammar.processor(2)
    prompt_ids = [1, 1]  # input prompt is ignored by the output grammar
    scores = torch.arange(len(PieceTokenizer.pieces), dtype=torch.float32).unsqueeze(0)
    masked = processor(torch.tensor([prompt_ids]), scores)
    assert torch.isneginf(masked[0, 0])  # cannot stop before producing JSON
    assert masked[0, 2] == scores[0, 2]  # valid token's model score is unchanged
    assert torch.isneginf(masked[0, 9])  # cannot begin with an unquoted KDE
    generated = [2, 3, 4]  # {"elements":[
    masked = processor(torch.tensor([prompt_ids + generated]), scores)
    assert torch.isneginf(masked[0, 7])  # no string as an element
    assert masked[0, 8] == scores[0, 8]  # object allowed
    generated += [8, 9, 10, 11, 12, 5, 6]
    masked = processor(torch.tensor([prompt_ids + generated]), scores)
    assert processor.state == DONE
    assert torch.isfinite(masked).sum().item() == 1 and masked[0, 0] == scores[0, 0]
    assert grammar.processor(2).state == START  # next invocation has fresh state


def test_processor_reports_invalid_generated_token_and_unsupported_batch():
    import torch

    grammar = JsonTokenGrammar(PieceTokenizer(), [0])
    scores = torch.zeros(1, len(PieceTokenizer.pieces))
    with pytest.raises(ValueError, match='single-sequence'):
        grammar.processor(0)(torch.tensor([[2], [2]]), scores)
    with pytest.raises(ValueError, match='violated'):
        grammar.processor(0)(torch.tensor([[7]]), scores)


@pytest.mark.parametrize('prefix', [
    '', '{', '{"elements":[', '{"elements":[{"name":"audit logs"',
    '{"elements":[{"name":"audit logs","requirements":["Protect audit logs."]',
])
def test_whitespace_only_tokens_cannot_loop_between_json_fields(prefix):
    class ProgressTokenizer(PieceTokenizer):
        pieces = PieceTokenizer.pieces + [',']

    grammar = JsonTokenGrammar(ProgressTokenizer(), [0])
    assert 13 not in grammar.allowed_ids(advance(START, prefix))


@pytest.mark.parametrize('prefix', [
    '{"elements":[{"name":"audit',
    '{"elements":[{"name":"audit logs","requirements":["Protect',
])
def test_whitespace_is_preserved_inside_names_and_requirements(prefix):
    grammar = JsonTokenGrammar(PieceTokenizer(), [0])
    assert 13 in grammar.allowed_ids(advance(START, prefix))


def test_formatting_whitespace_combined_with_structure_remains_legal():
    class FormattedTokenizer(PieceTokenizer):
        pieces = PieceTokenizer.pieces + ['\n  }', '\n  ']

    grammar = JsonTokenGrammar(FormattedTokenizer(), [0])
    state = advance(START, '{"elements":[]')
    assert 17 in grammar.allowed_ids(state)
    assert 18 not in grammar.allowed_ids(state)
    assert advance(state, '\n  }') == DONE
