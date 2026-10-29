# Task 2: Comparator

Compares the two KDE YAML files produced by [Task 1](../Task-1-Extractor/README.md)
and reports differences in element names and element requirements.

The completed v0/v1 comparison uses the reviewed Task-1
[v0 YAML](../Task-1-Extractor/submission/v0-v1/docker-cis-v0-kdes.yaml) and
[v1 YAML](../Task-1-Extractor/submission/v0-v1/docker-cis-v1-kdes.yaml).
Its two TEXT reports are the default inputs to the
[Task-3 executor](../Task-3-Executor/README.md).

## Functions

All three live in [comparator.py](comparator.py).

| Function | Purpose |
| --- | --- |
| `load_yaml_files(first, second)` | Loads two YAML files. Defaults to the Task 1 v0 and v1 outputs. |
| `compare_element_names(first, second, output_path)` | Writes element names found in only one file. Writes `NO DIFFERENCES IN REGARDS TO ELEMENT NAMES` if none. |
| `compare_element_requirements(first, second, output_path)` | Writes `NAME,REQU` tuples found in only one file. Writes `NO DIFFERENCES IN REGARDS TO ELEMENT REQUIREMENTS` if none. |

## Run

From the repository root:

```bash
python3 -m pip install "PyYAML>=6,<7"
python3 Task-2-Comparator/comparator.py
```

To compare other files, pass two YAML paths:

```bash
python3 Task-2-Comparator/comparator.py path/to/a.yaml path/to/b.yaml
```

The default input paths are resolved relative to the source file, so they do not
depend on the working directory. The comparator uses exact, case-sensitive
strings. It reports the symmetric difference: names or `(name, requirement)`
pairs appearing in only one input. Duplicate entries are removed, and output
lines are sorted. This is a text comparison; differently worded requirements
are reported as different even when their meanings may be similar.

## Outputs

Each CLI run writes or replaces these files in `Task-2-Comparator/submission/`:

- [name_differences.txt](submission/name_differences.txt): one changed element
  name per line, or `NO DIFFERENCES IN REGARDS TO ELEMENT NAMES`.
- [requirement_differences.txt](submission/requirement_differences.txt): one
  `NAME,REQU` pair per line, or
  `NO DIFFERENCES IN REGARDS TO ELEMENT REQUIREMENTS`.

For a requirement line, the first comma separates the name from the requirement;
the requirement itself may contain commas.

## Tests

There are three tests, one per required function, in
[tests/test_comparator.py](tests/test_comparator.py). From the repository root:

```bash
python3 -m pip install "pytest>=8,<10"
python3 -m pytest -q Task-2-Comparator/tests
```
