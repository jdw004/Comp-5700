# Task 2: Comparator

Compares the two KDE YAML files produced by [Task 1](../Task-1-Extractor/README.md)
and reports differences in element names and element requirements.

## Functions

All three live in `comparator.py`.

| Function | Purpose |
| --- | --- |
| `load_yaml_files(first, second)` | Loads two YAML files. Defaults to the Task 1 v0 and v1 outputs. |
| `compare_element_names(first, second, output_path)` | Writes element names found in only one file. Writes `NO DIFFERENCES IN REGARDS TO ELEMENT NAMES` if none. |
| `compare_element_requirements(first, second, output_path)` | Writes `NAME,REQU` tuples found in only one file. Writes `NO DIFFERENCES IN REGARDS TO ELEMENT REQUIREMENTS` if none. |

## Run

From the repository root:

```bash
python3 Task-2-Comparator/comparator.py
```

To compare other files, pass two YAML paths:

```bash
python3 Task-2-Comparator/comparator.py path/to/a.yaml path/to/b.yaml
```

## Outputs

Written to `submission/`:

- `name_differences.txt`
- `requirement_differences.txt`

## Tests

One test per function in `tests/test_comparator.py`. From the repository root:

```bash
python3 -m pytest -q Task-2-Comparator/tests
```
