import sys
from pathlib import Path

import yaml

TASK1_DIR = Path(__file__).resolve().parent.parent / "Task-1-Extractor" / "submission" / "v0-v1"
DEFAULT_INPUTS = (TASK1_DIR / "docker-cis-v0-kdes.yaml", TASK1_DIR / "docker-cis-v1-kdes.yaml")
OUTPUT_DIR = Path(__file__).resolve().parent / "submission"


def load_yaml_files(first=DEFAULT_INPUTS[0], second=DEFAULT_INPUTS[1]):
    return tuple(yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {} for path in (first, second))


def _names(kdes):
    return {element["name"] for element in kdes.values()}


def _pairs(kdes):
    return {(element["name"], req) for element in kdes.values() for req in element.get("requirements") or []}


def compare_element_names(first, second, output_path=OUTPUT_DIR / "name_differences.txt"):
    diff = sorted(_names(first) ^ _names(second))
    text = "\n".join(diff) if diff else "NO DIFFERENCES IN REGARDS TO ELEMENT NAMES"
    Path(output_path).write_text(text + "\n", encoding="utf-8")
    return Path(output_path)


def compare_element_requirements(first, second, output_path=OUTPUT_DIR / "requirement_differences.txt"):
    diff = sorted(_pairs(first) ^ _pairs(second))
    text = "\n".join(f"{name},{req}" for name, req in diff) if diff else "NO DIFFERENCES IN REGARDS TO ELEMENT REQUIREMENTS"
    Path(output_path).write_text(text + "\n", encoding="utf-8")
    return Path(output_path)


if __name__ == "__main__":
    OUTPUT_DIR.mkdir(exist_ok=True)
    first, second = load_yaml_files(*sys.argv[1:3])
    print(compare_element_names(first, second))
    print(compare_element_requirements(first, second))
