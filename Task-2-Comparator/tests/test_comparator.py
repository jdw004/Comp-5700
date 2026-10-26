import yaml

from comparator import compare_element_names, compare_element_requirements, load_yaml_files

V0 = {"element1": {"name": "ADD", "requirements": ["4.9 Use COPY"]}, "element2": {"name": "user", "requirements": ["4.1 Create user"]}}
V1 = {"element1": {"name": "ADD", "requirements": ["4.9 Use COPY", "4.10 New"]}, "element2": {"name": "secrets", "requirements": ["4.2 No secrets"]}}


def test_load_yaml_files(tmp_path):
    first, second = tmp_path / "a.yaml", tmp_path / "b.yaml"
    first.write_text(yaml.safe_dump(V0))
    second.write_text(yaml.safe_dump(V1))
    assert load_yaml_files(first, second) == (V0, V1)


def test_compare_element_names(tmp_path):
    out = compare_element_names(V0, V1, tmp_path / "names.txt")
    assert out.read_text().splitlines() == ["secrets", "user"]


def test_compare_element_requirements(tmp_path):
    out = compare_element_requirements(V0, V0, tmp_path / "reqs.txt")
    assert out.read_text().strip() == "NO DIFFERENCES IN REGARDS TO ELEMENT REQUIREMENTS"
