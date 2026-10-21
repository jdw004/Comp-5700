# Real Gemma chunk-size comparison

The requested comparison finished using cached `google/gemma-3-1b-it`, CPU
float32, four CPU threads, greedy decoding, and a 1.05 repetition penalty. One
model instance served all cases. No packages or weights were installed. These
are diagnostic excerpts, not the required two complete-document outputs.

## Method

Each configuration received exactly the same extracted v0 text: PDF pages
171–178 (ordinary sections, 11 eligible directives) and page 260 (dense checklist,
15 eligible directives). Every planned chunk was attempted with zero-shot,
few-shot, and chain-of-thought prompts, including one bounded retry when needed.
Source offsets reconstructed the entire excerpt for every configuration.

| Configuration | Source tokens | Numbered recommendations | Input budget | Output budget |
| --- | ---: | ---: | ---: | ---: |
| Baseline | 900 | 4 | 4,096 | 1,024 |
| Balanced | 1,800 | 8 | 8,192 | 2,048 |
| Aggressive | 3,600 | 16 | 12,288 | 3,072 |

All configurations used a 64-token overlap. Limits are upper bounds; section
boundaries and overlap affect the actual chunk count.

## Results

Coverage below counts distinct eligible source quotations retained after merging
and validation. It is an automatic coverage measure, not human-audited semantic
recall. The ordinary sections contain multiple directives for some controls, so
missing a quotation does not necessarily mean the entire control was omitted.

| Configuration | Source | Chunks | Calls / retries | Time | Accepted quotations | Persistent failures |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| Baseline | Ordinary | 3 | 10 / 1 | 696.6 s | 2 / 11 | Few-shot chunk 2 |
| Balanced | Ordinary | 2 | 6 / 0 | 221.4 s | 1 / 11 | None |
| Aggressive | Ordinary | 1 | 4 / 1 | 288.7 s | 1 / 11 | None |
| Baseline | Dense | 6 | 18 / 0 | 564.8 s | 15 / 15 | None |
| Balanced | Dense | 3 | 9 / 0 | 468.6 s | 9 / 15 | None |
| Aggressive | Dense | 1 | 3 / 0 | 357.0 s | 8 / 15 | None |

These are single sequential measurements, including generation, validation and
logging; they exclude model loading and chunk planning. They are not a reliable
full-document runtime forecast. Fewer calls did not consistently mean faster
execution, and the faster dense cases lost substantial coverage. No larger
configuration has been adopted as the production default. The baseline also
failed on an ordinary section, so it is not established as fully reliable.

## Validation changes and evidence

Generation used validation policy 5 and the original JSON decoder. During the
benchmark, two real false rejections were fixed: `sshd` versus `SSH daemon`, and
`apparmor` versus `AppArmor`. The table revalidates the unchanged real responses
with policy 6; it does not claim that inference was rerun. The newer decoder
version 2, which rejects whitespace-only tokens outside JSON string values,
was not used for these timing measurements.

Raw prompts, responses, retries, source excerpts and per-case metrics remain in
`.cache/verification/chunk-benchmark-v1/`. `report.json` preserves the original
policy-5 results. `revalidated-policy6.json` separately records every accepted
or rejected association, reasons, missing quotations, and original timings.

The executed commands were:

```bash
OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 PYTHONPATH=. python3 -u \
  .cache/verification/benchmark_chunks.py .cache/verification/chunk-benchmark-v1
PYTHONPATH=. python3 .cache/verification/review_chunk_benchmark.py \
  .cache/verification/chunk-benchmark-v1
```

The benchmark reports independent failed cases and continues the other cases to
permit comparison. It publishes no final YAMLs. Production extraction still
fails explicitly on a persistent generation failure; it never skips that chunk.

The full-PDF output requirement remains incomplete. CPU runtime and extraction
omissions both remain concerns; passing JSON validation alone is insufficient.
