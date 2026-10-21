"""Conservative, deterministic merging and source-supported requirement checks."""
from itertools import permutations

import pytest

from src.task1.consolidation import consolidate_kdes, normalize_kde_name
from src.task1.schemas import Element


def test_normalized_names_merge_and_requirements_are_deduplicated():
    result = consolidate_kdes([
        Element(" Docker   daemon ", ("1.1 Restrict access.", "1.2 Audit access.")),
        Element("docker daemon", ("1.2 Audit access.", "1.3 Protect configuration.")),
    ])
    assert result == (Element("Docker daemon", (
        "1.1 Restrict access.", "1.2 Audit access.", "1.3 Protect configuration.",
    )),)


def test_requirement_text_and_identifiers_remain_verbatim():
    requirement = "5.2.1 Keep /etc/Docker/config.json at mode 0600; set --user=App.\nRetain spacing."
    result = consolidate_kdes([Element("Configuration", (requirement, requirement))])
    assert result[0].requirements == (requirement,)


def test_equivalent_requirement_whitespace_keeps_an_actual_variant():
    variants = ["1.1 Restrict  access.", "1.1 Restrict\naccess.", "1.1 Restrict access."]
    result = consolidate_kdes([Element("Access", tuple(variants))])
    assert len(result[0].requirements) == 1
    assert result[0].requirements[0] == min(variants)


def test_requirement_case_values_and_identifiers_are_not_erased():
    requirements = ("1.1 Set --user=App.", "1.1 Set --user=app.", "1.2 Set --user=app.")
    assert consolidate_kdes([Element("User", requirements)])[0].requirements == requirements


def test_similar_but_distinct_security_concepts_stay_separate():
    names = ["Container privileges", "Container capabilities", "Docker daemon socket", "Docker daemon configuration"]
    assert len(consolidate_kdes([Element(name, ("1.1 Protect access.",)) for name in names])) == 4


def test_technical_tokens_remain_case_sensitive_in_names():
    names = ["Access to /etc/Docker", "Access to /etc/docker", "Flag --User", "Flag --user", "Setting `USER`", "Setting `user`"]
    assert len({normalize_kde_name(name) for name in names}) == len(names)
    assert len(consolidate_kdes([Element(name, ("1.1 Protect access.",)) for name in names])) == len(names)


def test_order_is_independent_of_input_and_strategy_order():
    inputs = [Element("zulu", ("3 Third.", "1 First.")), Element("ALPHA", ("2 Second.",)), Element("alpha", ("1 First.",))]
    expected = (Element("ALPHA", ("1 First.", "2 Second.")), Element("zulu", ("1 First.", "3 Third.")))
    for ordering in permutations(inputs):
        assert consolidate_kdes(ordering) == expected


def test_unicode_canonical_variants_merge():
    result = consolidate_kdes([Element("Café", ("1.1 Restrict access.",)), Element("Cafe\u0301", ("1.2 Audit access.",))])
    assert len(result) == 1 and result[0].name == "Café"


def test_invalid_and_empty_elements_are_excluded(caplog):
    result = consolidate_kdes([
        None, {}, Element("", ("valid",)), Element(" \n", ("valid",)), Element(7, ("valid",)),
        Element("empty", ()), Element("wrong collection", "not a list"),
        Element("bad", (None, "", " ", 7)), Element("valid", ("1.1 Keep.", None)),
    ])
    assert result == (Element("valid", ("1.1 Keep.",)),)
    assert "excluded" in caplog.text


def test_unsupported_and_demonstration_requirements_are_excluded():
    source = "1.1 Restrict Docker daemon access.\n1.2 Audit Docker daemon access."
    result = consolidate_kdes([
        Element("Docker daemon", ("1.1 Restrict Docker daemon access.", "Unsupported invented requirement.")),
        Element("Demonstration", ("DEMO-A.1 Restrict access to the Docker daemon socket.",)),
    ], source_text=source)
    assert result == (Element("Docker daemon", ("1.1 Restrict Docker daemon access.",)),)


def test_grounding_allows_pdf_whitespace_but_not_case_changes():
    result = consolidate_kdes([
        Element("Configuration", ("1.1 Keep /etc/Docker/config.", "1.1 Keep /etc/docker/config.")),
    ], source_text="1.1  Keep\n/etc/Docker/config.")
    assert result[0].requirements == ("1.1 Keep /etc/Docker/config.",)


def test_empty_input_has_no_fabricated_elements():
    assert consolidate_kdes([]) == ()
    assert consolidate_kdes([Element("Unsupported", ("requirement",))], source_text="") == ()


def test_invalid_source_type_is_rejected():
    with pytest.raises(TypeError):
        consolidate_kdes([], source_text=3)


@pytest.mark.parametrize('name', ['KDE', ' kde name ', 'Example KDE', 'element name'])
def test_schema_placeholder_names_are_not_security_entities(name):
    assert consolidate_kdes([Element(name, ('1.1 Restrict access.',))]) == ()


def test_reviewed_namespace_name_variants_merge_without_changing_requirements():
    requirement = "5.10 Ensure that the host's network namespace is not shared (Manual)"
    entries = [Element(name, (requirement,)) for name in (
        "host's network namespace", 'host_network_namespace', 'host’s network namespace',
    )]
    for ordering in permutations(entries):
        assert consolidate_kdes(ordering, source_text=requirement) == (
            Element("host's network namespace", (requirement,)),
        )


@pytest.mark.parametrize('names', [
    ('`host_namespace`', '`host namespace`'),
    ('--host_namespace', '--host-namespace'),
    ('/var/host_namespace', '/var/host namespace'),
    ("`host's`", '`host`'),
])
def test_prose_normalization_does_not_change_technical_identifiers(names):
    assert normalize_kde_name(names[0]) != normalize_kde_name(names[1])
