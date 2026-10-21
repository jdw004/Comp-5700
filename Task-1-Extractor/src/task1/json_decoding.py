"""Constrain JSON structure while leaving all extraction values to Gemma.

No KDE names or requirements are provided here. This finite-state grammar permits
only the assignment's object/array/string structure, with canonical field order.
Normal schema/source validation still runs after generation. Token limits and
repetition stops remain errors; this module never completes a partial response.
"""
from typing import Any


DECODING_VERSION = 2
# (phase, fixed-literal offset, escape/Unicode digits remaining, string nonempty)
State = tuple[str, int, int, bool]
START: State = ('root', 0, 0, False)
DONE: State = ('done', 0, 0, False)
WHITESPACE = frozenset(' \t\r\n')
LITERALS = {
    'root': ('{', 'elements_key'),
    'elements_key': ('"elements"', 'elements_colon'),
    'elements_colon': (':', 'elements_open'),
    'elements_open': ('[', 'element_or_end'),
    'element_start': ('{', 'name_key'),
    'name_key': ('"name"', 'name_colon'),
    'name_colon': (':', 'name_open'),
    'name_open': ('"', 'name_string'),
    'after_name': (',', 'requirements_key'),
    'requirements_key': ('"requirements"', 'requirements_colon'),
    'requirements_colon': (':', 'requirements_open'),
    'requirements_open': ('[', 'requirement_open'),
    'requirement_open': ('"', 'requirement_string'),
    'element_close': ('}', 'after_element'),
    'root_close': ('}', 'done'),
}
BRANCHES = {
    'element_or_end': {'{': 'name_key', ']': 'root_close'},
    'after_requirement': {',': 'requirement_open', ']': 'element_close'},
    'after_element': {',': 'element_start', ']': 'root_close'},
}


def advance(state: State, text: str) -> State | None:
    """Consume a decoded token fragment; None means an invalid JSON/schema prefix."""
    for char in text:
        phase, offset, escape, nonempty = state
        if phase in {'name_string', 'requirement_string'}:
            if escape > 1:
                if char not in '0123456789abcdefABCDEF':
                    return None
                state = (phase, 0, escape - 1 if escape > 2 else 0, True)
            elif escape == 1:
                if char == 'u':
                    state = (phase, 0, 5, nonempty)
                elif char in '"\\/bfnrt':
                    state = (phase, 0, 0, True)
                else:
                    return None
            elif char == '"':
                if not nonempty:
                    return None
                state = ('after_name' if phase == 'name_string' else 'after_requirement', 0, 0, False)
            elif char == '\\':
                state = (phase, 0, 1, nonempty)
            elif ord(char) < 32 or 0xD800 <= ord(char) <= 0xDFFF:
                return None
            else:
                state = (phase, 0, 0, nonempty or not char.isspace())
            continue
        if char in WHITESPACE and offset == 0:
            continue
        if phase in LITERALS:
            literal, following = LITERALS[phase]
            if char != literal[offset]:
                return None
            state = ((following, 0, 0, False) if offset + 1 == len(literal)
                     else (phase, offset + 1, 0, False))
        else:
            following = BRANCHES.get(phase, {}).get(char)
            if following is None:
                return None
            state = (following, 0, 0, False)
    return state


class JsonTokenGrammar:
    """Reuse token spellings and allowed-token sets across all model invocations.

    Gemma's text tokenizer uses a compositional decoder. A dummy leading token
    preserves word-boundary spaces when decoding individual vocabulary pieces.
    Standalone byte-fallback tokens are excluded: their decoded character depends
    on surrounding byte tokens. Unicode vocabulary tokens and JSON Unicode
    escapes remain available, so the grammar is not restricted to ASCII values.
    """

    def __init__(self, tokenizer: Any, eos_token_ids: list[int]) -> None:
        self.tokenizer = tokenizer
        self.eos_ids = tuple(eos_token_ids)
        if not self.eos_ids or any(isinstance(i, bool) or not isinstance(i, int) or i < 0 for i in self.eos_ids):
            raise ValueError('JSON decoding requires an end-of-sequence token.')
        self.pieces: dict[int, str] | None = None
        self.allowed_cache: dict[State, tuple[int, ...]] = {}
        self.mask_cache: dict[tuple[State, str, str, int], Any] = {}

    def _prepare(self) -> None:
        if self.pieces is not None:
            return
        special = set(self.tokenizer.all_special_ids) | set(self.eos_ids)
        pieces = {}
        for token_id in sorted(set(self.tokenizer.get_vocab().values()) - special):
            token = self.tokenizer.convert_ids_to_tokens(token_id)
            if token.startswith('<0x') and token.endswith('>'):
                continue
            decoded = self.tokenizer.convert_tokens_to_string(['x', token])
            if not decoded.startswith('x'):
                raise ValueError('Tokenizer decoder is incompatible with the Gemma JSON grammar.')
            piece = decoded[1:]
            if piece and '\ufffd' not in piece:
                pieces[token_id] = piece
        self.pieces = pieces

    def allowed_ids(self, state: State) -> tuple[int, ...]:
        if state == DONE:
            return self.eos_ids
        self._prepare()
        if state not in self.allowed_cache:
            assert self.pieces is not None
            # A real failure repeated indentation indefinitely between fields.
            # Require syntax progress outside values; spaces within quoted names
            # and source requirements remain available. Tokens combining normal
            # formatting with punctuation are still valid.
            in_value = state[0] in {'name_string', 'requirement_string'}
            allowed = tuple(token_id for token_id, piece in self.pieces.items()
                            if (in_value or not piece.isspace())
                            and advance(state, piece) is not None)
            if not allowed:
                raise ValueError(f'No vocabulary token can continue JSON phase {state[0]}.')
            self.allowed_cache[state] = allowed
        return self.allowed_cache[state]

    def processor(self, input_length: int) -> 'JsonSchemaLogitsProcessor':
        return JsonSchemaLogitsProcessor(self, input_length)


class JsonSchemaLogitsProcessor:
    """Mask structurally invalid next tokens; never insert model output text."""

    def __init__(self, grammar: JsonTokenGrammar, input_length: int) -> None:
        self.grammar = grammar
        self.consumed = input_length
        self.state = START

    def __call__(self, input_ids: Any, scores: Any) -> Any:
        if len(input_ids) != 1:
            raise ValueError('Task 1 JSON decoding supports single-sequence greedy generation.')
        self.grammar._prepare()
        assert self.grammar.pieces is not None
        for value in input_ids[0][self.consumed:]:
            token_id = int(value)
            if token_id in self.grammar.eos_ids and self.state == DONE:
                continue
            piece = self.grammar.pieces.get(token_id)
            next_state = advance(self.state, piece) if piece is not None else None
            if next_state is None:
                raise ValueError('Generated token violated the JSON decoding grammar.')
            self.state = next_state
        self.consumed = len(input_ids[0])
        key = (self.state, str(scores.device), str(scores.dtype), scores.shape[-1])
        if key not in self.grammar.mask_cache:
            mask = scores.new_full((scores.shape[-1],), float('-inf'))
            allowed = [i for i in self.grammar.allowed_ids(self.state) if i < scores.shape[-1]]
            if not allowed:
                raise ValueError('JSON grammar tokens exceed the model vocabulary.')
            mask[allowed] = 0
            self.grammar.mask_cache[key] = mask
        return scores + self.grammar.mask_cache[key]
