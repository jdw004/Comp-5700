"""Strict model-response JSON and schema validation, with conservative recovery."""
from dataclasses import dataclass
import json
import re
from typing import Any

from .schemas import Element, ExtractionError


class ResponseValidationError(ExtractionError):
    """The model returned invalid JSON or data outside the required schema."""


@dataclass(frozen=True)
class ParsedResponse:
    elements: tuple[Element, ...]
    recoveries: tuple[str, ...] = ()


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ResponseValidationError(f"Duplicate JSON property {key!r} is ambiguous.")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    raise ResponseValidationError(f"Nonstandard JSON constant {value!r} is not allowed.")


def _load_json(text: str) -> Any:
    try:
        return json.loads(text, object_pairs_hook=_unique_object, parse_constant=_reject_constant)
    except json.JSONDecodeError as exc:
        raise ResponseValidationError(
            f"Invalid JSON at line {exc.lineno}, column {exc.colno}: {exc.msg}."
        ) from exc
    except RecursionError as exc:
        raise ResponseValidationError("JSON nesting is too deep to parse safely.") from exc
    except ResponseValidationError:
        raise
    except ValueError as exc:
        # json.loads also raises plain ValueError for Python's integer-size
        # limit. Keep that failure inside the same bounded model-retry path.
        raise ResponseValidationError(f"Invalid JSON value: {exc}") from exc


def validate_response_schema(value: Any) -> tuple[Element, ...]:
    """Validate the exact elements/name/requirements structure without coercion.

    Empty elements lists are valid for chunks without requirements. KDEs must
    have at least one requirement. Original spelling, whitespace, duplicates,
    and list order are preserved; this function does no consolidation.
    """
    if not isinstance(value, dict) or set(value) != {"elements"}:
        raise ResponseValidationError("Response must be an object with exactly the 'elements' property.")
    if not isinstance(value["elements"], list):
        raise ResponseValidationError("elements must be a list.")
    elements: list[Element] = []
    for index, element in enumerate(value["elements"]):
        label = f"elements[{index}]"
        if not isinstance(element, dict) or set(element) != {"name", "requirements"}:
            raise ResponseValidationError(f"{label} must contain exactly name and requirements.")
        name, requirements = element["name"], element["requirements"]
        if not isinstance(name, str) or not name.strip():
            raise ResponseValidationError(f"{label}.name must be a nonempty string.")
        if not isinstance(requirements, list) or not requirements:
            raise ResponseValidationError(f"{label}.requirements must be a nonempty list of strings.")
        for requirement_index, requirement in enumerate(requirements):
            if not isinstance(requirement, str) or not requirement.strip():
                raise ResponseValidationError(
                    f"{label}.requirements[{requirement_index}] must be a nonempty string."
                )
        elements.append(Element(name, tuple(requirements)))
    return tuple(elements)


def _close_containers(text: str) -> str | None:
    """Repair missing closing brackets only; never alter strings or values.

    Gemma sometimes emits a complete quoted requirement but forgets its array's
    closing bracket. Insert at most four unambiguously nested closers. Unclosed
    strings, dangling commas/colons, extra closers and arbitrary prose remain
    invalid. The result still has to pass strict JSON and the complete schema.
    Generation stopped by length/repetition is rejected before this parser runs.
    """
    stack: list[str] = []
    output: list[str] = []
    in_string = escaped = False
    inserted = 0
    previous = ""
    for char in text:
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        elif char == '"':
            in_string = True
        elif char in "{[":
            stack.append("}" if char == "{" else "]")
        elif char in "}]":
            if char not in stack:
                return None
            while stack[-1] != char:
                if previous not in {'"', '}', ']'}:
                    return None
                if inserted >= 4:
                    return None
                output.append(stack.pop())
                inserted += 1
            stack.pop()
        output.append(char)
        if not char.isspace():
            previous = char
    if in_string or (stack and previous not in {'"', '}', ']'}):
        return None
    inserted += len(stack)
    if not 1 <= inserted <= 4:
        return None
    return "".join(output) + "".join(reversed(stack))


def parse_model_response(response: str) -> ParsedResponse:
    """Parse JSON first, then recover fences/BOM or missing container closers.

    Recovery never invents fields, repairs missing content, extracts a guessed
    object from prose, or evaluates Python. Unsupported syntax requires a new
    model response. Raw response preservation belongs to the invocation record.
    """
    if not isinstance(response, str):
        raise ResponseValidationError("Model response must be a string.")
    recoveries: list[str] = []
    try:
        value = _load_json(response)
    except ResponseValidationError:
        cleaned = response.strip()
        if cleaned.startswith("\ufeff"):
            cleaned = cleaned[1:].lstrip()
            recoveries.append("bom")
        fence = re.fullmatch(r"```(?:json)?[ \t]*\r?\n(.*?)\r?\n```", cleaned, re.DOTALL | re.IGNORECASE)
        if fence:
            cleaned = fence.group(1)
            recoveries.append("markdown-fence")
        try:
            value = _load_json(cleaned)
        except ResponseValidationError:
            repaired = _close_containers(cleaned)
            if repaired is None:
                raise
            value = _load_json(repaired)
            recoveries.append("missing-closing-delimiters")
    return ParsedResponse(validate_response_schema(value), tuple(recoveries))
