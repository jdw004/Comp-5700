# Gemma loading, inference, and document chunking

This component provides reusable model and chunking utilities. The separate
[extraction orchestrator](EXTRACTION.md) now connects them to JSON validation and
invocation records, [KDE consolidation, YAML output, and TEXT logs](OUTPUTS.md).
The extraction CLI is available through `python -m src.task1`. See the repository
[README](../README.md) for options, setup, and current verification results.

## Setup and model access

Use Python 3.10+ and the project environment:

```bash
source .venv/bin/activate
python -m pip install -r requirements.txt
```

The added dependencies are `torch>=2.6,<3` and `transformers>=4.50,<5`.
The wrapper uses one explicit device, so `accelerate` is not required. Transformers
installs Hugging Face Hub tooling as a dependency. Frameworks are imported only
when the wrapper first loads; prompt generation and mock tests do not need them.

The mandatory checkpoint is [google/gemma-3-1b-it](https://huggingface.co/google/gemma-3-1b-it).
Accept its license while signed into Hugging Face, then authenticate locally:

```bash
hf auth login
```

Older Hub installations provide `huggingface-cli login` instead. Use an account
with model access and a read token. The Hub can also read `HF_TOKEN` from your
private environment. Do not put tokens in source files, commands committed to the
repository, or test fixtures. Authentication is handled by the Hub, not by custom
credential storage.

A first load downloads the tokenizer and weights. `cache_dir` selects the cache;
`local_files_only=True` prevents downloads and requires a populated cache. Load
failures raise `ModelError` with license/authentication, download/cache, and
hardware troubleshooting instructions. Errors never trigger another model or
fabricated responses.

## Model wrapper

```python
from src.task1.model import GemmaModel, ModelConfig
from src.task1.prompts import build_zero_shot_prompt

# Create once per execution. Reuse this instance for both PDFs and all prompts.
model = GemmaModel(ModelConfig(
    device="auto",
    max_input_tokens=4096,
    max_new_tokens=1024,
    cache_dir=".cache/huggingface",
)).load()

# Repeated model.load() calls are idempotent.
result = model.generate(build_zero_shot_prompt(
    "synthetic-example.pdf", "1.1 Restrict Docker daemon access."
))
print(result.text)
print(result.input_tokens, result.output_tokens, result.finish_reason)
```

Task 1 defaults to `constrain_json=True`. A cached finite-state token grammar
allows only the `elements` / `name` / `requirements` JSON structure, with the
name field first. All names and requirement strings are still selected by Gemma
from its logits; the grammar provides no extraction values. It prevents string
items in `elements`, missing required fields, Markdown fences, and early EOS.
Normal schema and source checks still run afterward. Length/repetition stops are
still invalid and get the existing bounded retry; no missing response is completed
programmatically. Vocabulary/mask caches are shared across invocations, with
fresh parsing state for each response. Native Unicode tokens and JSON escapes
are supported; incomplete UTF-8 byte-fallback tokens are excluded.

Decoder version 2 also excludes whitespace-only tokens outside quoted values to
prevent an observed indentation loop. Whitespace inside names and requirements,
and tokens combining punctuation with formatting whitespace, remain supported.
This does not prevent every possible repetition of complete objects. Decoder and
quality-policy versions participate in checkpoint fingerprints; changing either
requires a fresh output directory.

For generic text experiments outside the extractor, explicitly use
`ModelConfig(constrain_json=False)`. The Task 1 CLI uses the required JSON grammar.
This setting participates in the checkpoint fingerprint.

`AutoTokenizer` and `AutoModelForCausalLM` load exactly `google/gemma-3-1b-it`.
Alternative checkpoints are rejected. All calls use `apply_chat_template` with
a text user message and `add_generation_prompt=True`, matching the model card's
text-only interface. Generation uses `model.eval()`, `torch.inference_mode()`,
`do_sample=False`, and one beam. Input IDs remain integer tensors; only model
weights use a selected floating-point dtype. Only tokens after the input sequence
are decoded, with special tokens removed.

`auto` selects CUDA, then Apple Silicon MPS, then CPU. CUDA uses bfloat16 when
supported and float16 otherwise. CPU and MPS conservatively use float32, trading
memory and speed for numerical compatibility. An explicitly requested unavailable
device raises an error instead of silently changing hardware. Actual memory needs
include weights, attention caches, and intermediate tensors; CPU inference on long
benchmarks can be slow. Reduce input/chunk/output limits if memory is constrained.
Greedy decoding is repeatable within a fixed setup, but identical results across
different hardware/library versions are not guaranteed.

One wrapper owns one tokenizer and model. A lock prevents duplicate concurrent
loads and serializes generation. There is no global singleton: creating multiple
wrappers can load multiple copies, so pass the same instance between callers.

`GenerationResult` includes the raw decoded `text`, original `prompt`, fully
rendered chat prompt, input/output token counts, and `finish_reason`. A response
that exhausts `max_new_tokens` without an EOS token has `finish_reason="length"`
and emits a warning. It may be incomplete JSON; this utility does not parse or
claim extraction success. `generate(..., max_new_tokens=...)` supports a per-call
output limit and checks the context again. Re-plan chunks if increasing that limit.

## Chunk planning

```python
from src.task1 import validate_and_extract_pdfs
from src.task1.chunking import build_chunk_prompts, chunk_document

# model is the same loaded GemmaModel from above.
documents = validate_and_extract_pdfs(["docker-cis-v0.pdf", "docker-cis-v1.pdf"])
chunks = chunk_document(
    documents[0],
    model.tokenizer,
    context_window=model.context_window,
    max_input_tokens=model.config.max_input_tokens,
    max_new_tokens=model.config.max_new_tokens,
    chunk_size_tokens=900,
    overlap_tokens=64,
)
prompts = build_chunk_prompts(chunks[0])
assert set(prompts) == {"zero-shot", "few-shot", "chain-of-thought"}
# Each value is ready for model.generate(). Planning itself performs no inference.
```

The wrapper reads the context limit from the loaded checkpoint configuration and
also respects a finite tokenizer limit. The 1B model card specifies a 32K context;
this implementation does not assume the 128K window of larger Gemma models.

`chunk_size_tokens` caps source text tokens, while `max_input_tokens` caps the
entire chat input. The effective input budget is the smaller of max_input_tokens
and context_window minus max_new_tokens. The actual tokenizer measures each
candidate with all three complete prompt templates, including the fictional
few-shot examples and chat special tokens. A candidate must fit every strategy.
Insufficient room for instructions or even one source character raises an error.
No tokenizer truncation is used.

An optional `prompt_suffix` reserves additional instructions. Both original and
suffixed prompts are checked. Pass the same suffix to `build_chunk_prompts` when
using that reservation; any other prompt edits require rechecking the budget.
The extraction orchestrator uses the existing `RETRY_SUFFIX` for its bounded
retry. The model and chunking utilities themselves do not execute retries.

Heading and numbered-recommendation boundaries are preferred in the latter half
of each fitting chunk, followed by paragraphs, lines, and whitespace. Very long
sections without useful boundaries split at Unicode character boundaries.
Candidate sizes are measured in tokens, and chunks are sliced directly from the
original document text. This preserves characters that tokenizer decoding might
otherwise normalize. Subword token counts can be slightly nonmonotonic; every
chosen slice is checked, although packing is not necessarily maximally dense.

Overlap is measured using the tokenizer and capped by both `overlap_tokens` and
half the preceding chunk's source tokens. This avoids nearly identical successive
chunks when prompt overhead leaves little room. The overlap start is aligned
forward to a heading, paragraph, line or word boundary so a partial word is not
presented as a new requirement. Overlap may be reduced further
for progress, with a warning if dropped entirely. Every source character still
appears in at least one chunk, including page separators and trailing whitespace.

Each `Chunk` preserves:

- `text`: an exact slice of `Document.text`.
- `start` and `end`: character offsets, with end exclusive.
- `pages`: all intersecting source page numbers.
- `sections`: the most recent recognized heading at the start and headings inside
  the chunk. Recognition covers numbered, Markdown, and uppercase headings; it is
  heuristic and does not infer a complete section hierarchy.
- `source_filename` and `input_position`: identity even when the same PDF appears
  twice. Page/section metadata is separate from the unmodified source slice.

This utility sends no requests and extracts no KDEs. It makes prompts available
for every chunk and every strategy; the extraction orchestrator executes them all.

## Verification

Run the offline tests using an environment with pytest:

```bash
python -m pytest -q tests/test_model.py tests/test_chunking.py tests/test_prompts.py
python -m pytest -q
```

Model tests replace framework interfaces only inside tests. They check one-time
loading, checkpoint identity, devices/dtypes, chat templating, greedy generation,
new-token decoding, context bounds, output limits, and failure behavior. Chunk
tests use a UTF-8 byte tokenizer double so character-count shortcuts cannot pass;
they check exact coverage, overlap, boundaries, Unicode, metadata, output reserves,
and applying all strategies with a single wrapper. No network access or weights
are needed for these tests. PDF tests additionally require PyMuPDF.

Current environment verification is recorded in [the extraction review](EXTRACTION_RUN_REVIEW.md).
The installed packages and cached real Gemma checkpoint now work on CPU in this
session. The original user run also demonstrated MPS inference. CUDA remains
unit-tested only. No packages were installed during the repetition fix.

Dense numbered recommendations are capped with `max_recommendations=4` (CLI:
`--max-recommendations-per-chunk`). Every source character remains covered.
Greedy generation uses a 1.05 repetition penalty. A guard examines generated
tokens only and stops three consecutive exact copies of a 16–256 token block.
Such output has `finish_reason="repetition"` and triggers the bounded retry.
The guard does not ban repeated JSON keys or accept unfinished results.

Cache-only loading first resolves the mandatory model ID with Hugging Face Hub's
`snapshot_download(..., local_files_only=True)`, then passes the local snapshot
to both auto classes. This avoids tokenizer metadata requests in Transformers
versions that otherwise ignore cache-only mode for that metadata lookup.
