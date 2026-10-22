# Task 1: reviewed v0/v1 deliverables

- `docker-cis-v0-kdes.yaml`: 148 KDEs, 186 requirement associations.
- `docker-cis-v1-kdes.yaml`: 158 KDEs, 207 requirement associations.
- `llm_outputs.txt`: unchanged raw TEXT log of all 1,955 real Gemma invocations,
  including failed attempts. It contains model name, exact prompt, prompt type,
  and output for each invocation.
- `review.json`: input/output/log hashes, completed passes, and coverage findings.

The complete run used `google/gemma-3-1b-it` on an RTX 3070 on October 21, 2026.
These YAMLs are reviewed postprocessing of the saved responses under validation
policy 7; inference used policy 6. No new KDEs or requirements were invented and
no additional model calls were made for the review. The original local run
outputs and checkpoint remain under `outputs/windows-gpu-v0-v1/`, ignored by Git.

The automatic assessed-title check finds 104/117 titles represented for v0 and
111/117 for v1. This is not full semantic recall. Missing title lists and
limitations are recorded in `review.json`; related remediation text may still
be represented. See [the completed-run review](../../docs/COMPLETED_RUN_REVIEW.md)
for provenance, tests, rejection warnings, and known omissions. Use these
reviewed YAMLs as the Task 1 artifacts rather than the original unreviewed pair.

The prompts are in [PROMPT.md](../../PROMPT.md); source code and tests remain in
`../../src/task1/` and `../../tests/`.
