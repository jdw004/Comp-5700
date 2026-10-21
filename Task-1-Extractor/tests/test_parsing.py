"""Strict schema validation and safe response-format recovery."""
import json

import pytest

from src.task1.parsing import ResponseValidationError, parse_model_response


VALID = {"elements": [{"name": "Docker daemon", "requirements": ["1.1 Restrict access.", "1.2 Audit access."]}]}


def test_valid_json_preserves_one_to_many_requirements():
    parsed = parse_model_response(json.dumps(VALID))
    assert parsed.elements[0].name == "Docker daemon"
    assert parsed.elements[0].requirements == ("1.1 Restrict access.", "1.2 Audit access.")
    assert parsed.recoveries == ()


def test_empty_elements_is_valid():
    assert parse_model_response('{"elements": []}').elements == ()


def test_names_requirements_order_and_duplicates_are_not_normalized_or_merged():
    element = {"name": "  Docker daemon  ", "requirements": ["1.1 Keep  spacing.\n", "1.1 Keep  spacing.\n"]}
    parsed = parse_model_response(json.dumps({"elements": [element, element]}))
    assert len(parsed.elements) == 2
    assert parsed.elements[0].name == element["name"]
    assert parsed.elements[0].requirements == tuple(element["requirements"])


@pytest.mark.parametrize("prefix,suffix,recoveries", [
    ("```json\n", "\n```", ("markdown-fence",)),
    (" \n```JSON\r\n", "\r\n```\n ", ("markdown-fence",)),
    ("```\n", "\n```", ("markdown-fence",)),
    ("\ufeff", "", ("bom",)),
    ("\ufeff```json\n", "\n```", ("bom", "markdown-fence")),
])
def test_safe_format_recovery(prefix, suffix, recoveries):
    parsed = parse_model_response(prefix + json.dumps(VALID) + suffix)
    assert parsed.elements[0].name == "Docker daemon"
    assert parsed.recoveries == recoveries


@pytest.mark.parametrize("payload", [
    None, [], "text", 1, True, {}, {"elements": None}, {"elements": {}},
    {"elements": "list"}, {"elements": [], "extra": True},
    {"elements": [None]}, {"elements": ["name"]}, {"elements": [{}]},
    {"elements": [{"name": "Docker"}]},
    {"elements": [{"name": "Docker", "requirements": ["requirement"], "extra": 1}]},
    {"elements": [{"name": "", "requirements": ["requirement"]}]},
    {"elements": [{"name": " \n", "requirements": ["requirement"]}]},
    {"elements": [{"name": 7, "requirements": ["requirement"]}]},
    {"elements": [{"name": "Docker", "requirements": "requirement"}]},
    {"elements": [{"name": "Docker", "requirements": []}]},
    {"elements": [{"name": "Docker", "requirements": [""]}]},
    {"elements": [{"name": "Docker", "requirements": [" "]}]},
    {"elements": [{"name": "Docker", "requirements": [None]}]},
    {"elements": [{"name": "Docker", "requirements": [False]}]},
    {"elements": [{"name": "Docker", "requirements": [{"text": "requirement"}]}]},
])
def test_invalid_schema_is_rejected(payload):
    with pytest.raises(ResponseValidationError):
        parse_model_response(json.dumps(payload))


@pytest.mark.parametrize("response", [
    "", "not JSON", "{'elements': []}", '{"elements": [],}',
    '{"elements": [', 'Answer: {"elements": []}', '{"elements": []} trailing text',
    '```json\n{"elements": []}', '```python\n{"elements": []}\n```',
    '{"elements": []} {"elements": []}',
    '__import__("os").getcwd()',
])
def test_unsafe_or_ambiguous_repair_requires_new_model_output(response):
    with pytest.raises(ResponseValidationError):
        parse_model_response(response)


@pytest.mark.parametrize("response", [
    '{"elements": [], "elements": []}',
    '{"elements": [{"name":"first", "name":"second", "requirements":["r"]}]}',
    '{"elements": NaN}', '{"elements": Infinity}', '{"elements": -Infinity}',
])
def test_nonstandard_json_and_duplicate_properties_rejected(response):
    with pytest.raises(ResponseValidationError):
        parse_model_response(response)


def test_non_string_response_rejected():
    with pytest.raises(ResponseValidationError, match="must be a string"):
        parse_model_response(None)


def test_schema_error_locates_the_invalid_requirement():
    response = '{"elements": [{"name": "Docker", "requirements": ["valid", 3]}]}'
    with pytest.raises(ResponseValidationError, match=r"elements\[0\].requirements\[1\]"):
        parse_model_response(response)


@pytest.mark.parametrize('response', [
    '{"elements":[{"name":"Socket","requirements":["1.1 Restrict socket access."}]}',
    '{"elements":[{"name":"Socket","requirements":["1.1 Restrict socket access."]}',
    '```json\n{"elements":[{"name":"Socket","requirements":["1.1 Restrict socket access."}]}\n```',
])
def test_missing_closing_delimiters_preserve_complete_requirements(response):
    parsed = parse_model_response(response)
    assert parsed.elements[0].name == 'Socket'
    assert parsed.elements[0].requirements == ('1.1 Restrict socket access.',)
    assert 'missing-closing-delimiters' in parsed.recoveries


@pytest.mark.parametrize('response', [
    '{"elements":[{"name":"Socket","requirements":["unfinished',
    '{"elements":[{"name":"Socket","requirements":["complete",}',
    '{"elements":[{"name":"Socket","requirements":',
    '{"elements":[',
    '{"elements":[]}}',
    '{"elements":[{"name":"Socket"}',
])
def test_delimiter_recovery_does_not_invent_missing_content(response):
    with pytest.raises(ResponseValidationError):
        parse_model_response(response)


def test_delimiter_recovery_preserves_brackets_inside_quoted_commands():
    requirement = '1.1 Inspect with docker inspect --format "{{.Config.User}}"; preserve [brackets].'
    source = {'elements': [{'name': 'Container user', 'requirements': [requirement]}]}
    raw = json.dumps(source)[:-1]
    parsed = parse_model_response(raw)
    assert parsed.elements[0].requirements == (requirement,)
    assert parsed.recoveries == ('missing-closing-delimiters',)
