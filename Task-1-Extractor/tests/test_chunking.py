"""Token budgets, exact coverage, boundaries and source metadata without weights."""
from pathlib import Path

import pytest

from src.task1.chunking import build_chunk_prompts, chunk_document
from src.task1.model import GemmaModel, ModelConfig, count_prompt_tokens
from src.task1.prompts import BUILDERS, RETRY_SUFFIX
from src.task1.schemas import Document, ExtractionError, Page


def document_from_pages(*pages):
    blocks = []
    metadata = []
    offset = 0
    for number, text in enumerate(pages, 1):
        block = f"[Page {number}]\n{text}\n\n"
        blocks.append(block)
        metadata.append(Page(number, text, offset, offset + len(block)))
        offset += len(block)
    return Document("fixture.pdf", Path("/fixtures/fixture.pdf"), "".join(blocks), tuple(metadata), 2)


def plain_document(text):
    return Document("fixture.pdf", Path("/fixtures/fixture.pdf"), text, (), 1)


def options(tokenizer, size=120, overlap=20, suffix=""):
    overhead = max(count_prompt_tokens(tokenizer, builder("fixture.pdf", "") + suffix) for builder in BUILDERS.values())
    return dict(context_window=overhead + size + 100, max_input_tokens=overhead + size,
                max_new_tokens=100, chunk_size_tokens=size, overlap_tokens=overlap,
                prompt_suffix=suffix)


def assert_exact_coverage(document, chunks):
    end = 0
    pieces = []
    for chunk in chunks:
        assert chunk.start <= end < chunk.end
        assert chunk.text == document.text[chunk.start:chunk.end]
        pieces.append(chunk.text[end - chunk.start:])
        end = chunk.end
    assert end == len(document.text)
    assert "".join(pieces) == document.text


def test_every_character_preserved_with_page_and_input_metadata(tokenizer):
    document = document_from_pages(
        "1 Docker daemon\n" + "Protect settings. " * 40,
        "2 Container security\n" + "Restrict resources. " * 40,
    )
    config = options(tokenizer)
    chunks = chunk_document(document, tokenizer, **config)
    assert len(chunks) > 2
    assert_exact_coverage(document, chunks)
    assert {page for chunk in chunks for page in chunk.pages} == {1, 2}
    for chunk in chunks:
        assert chunk.source_filename == document.filename
        assert chunk.input_position == 2
        expected_pages = tuple(p.number for p in document.pages if p.start < chunk.end and p.end > chunk.start)
        assert chunk.pages == expected_pages
        assert len(tokenizer.encode(chunk.text, add_special_tokens=False)) <= config["chunk_size_tokens"]
        prompts = build_chunk_prompts(chunk)
        assert set(prompts) == {"zero-shot", "few-shot", "chain-of-thought"}
        for strategy, prompt in prompts.items():
            assert prompt == BUILDERS[strategy](document.filename, chunk.text)
            assert count_prompt_tokens(tokenizer, prompt) + config["max_new_tokens"] <= config["context_window"]
            assert count_prompt_tokens(tokenizer, prompt) <= config["max_input_tokens"]
    for previous, current in zip(chunks, chunks[1:]):
        overlap = document.text[current.start:previous.end]
        assert len(tokenizer.encode(overlap, add_special_tokens=False)) <= config["overlap_tokens"]
    assert any(current.start < previous.end for previous, current in zip(chunks, chunks[1:]))


def test_numbered_headings_preferred_over_mid_requirement_split(tokenizer):
    first = "1 Docker daemon\n" + "alpha " * 12 + "\n"
    second = "2 Container settings\n" + "bravo " * 12 + "\n"
    document = plain_document(first + second)
    chunks = chunk_document(document, tokenizer, **options(tokenizer, size=120, overlap=0))
    assert chunks[0].end == len(first)
    assert chunks[0].sections == ("1 Docker daemon",)
    assert chunks[1].sections == ("2 Container settings",)
    assert_exact_coverage(document, chunks)


def test_heading_context_retained_when_section_spans_chunks(tokenizer):
    document = plain_document("3.1 Docker daemon permissions\n" + "lowercase content " * 100)
    chunks = chunk_document(document, tokenizer, **options(tokenizer))
    assert len(chunks) > 2
    assert all("3.1 Docker daemon permissions" in chunk.sections for chunk in chunks)


def test_paragraph_boundaries_preferred(tokenizer):
    first = "first paragraph " * 4 + "\n\n"
    document = plain_document(first + "second paragraph " * 6)
    chunks = chunk_document(document, tokenizer, **options(tokenizer, size=100, overlap=0))
    assert chunks[0].end == len(first)


def test_unbroken_unicode_text_split_without_loss(tokenizer):
    document = plain_document("配置🙂café" * 100)
    chunks = chunk_document(document, tokenizer, **options(tokenizer, size=80, overlap=13))
    assert_exact_coverage(document, chunks)
    assert all(len(chunk.text.encode("utf-8")) <= 80 for chunk in chunks)
    assert all("\ufffd" not in chunk.text for chunk in chunks)


def test_no_overlap_can_reconstruct_by_concatenation(tokenizer):
    document = plain_document("word " * 100)
    chunks = chunk_document(document, tokenizer, **options(tokenizer, overlap=0))
    assert "".join(chunk.text for chunk in chunks) == document.text
    assert all(a.end == b.start for a, b in zip(chunks, chunks[1:]))


def test_short_document_is_not_unnecessarily_split(tokenizer):
    document = plain_document("1.1 Restrict access.")
    chunks = chunk_document(document, tokenizer, **options(tokenizer))
    assert len(chunks) == 1
    assert chunks[0].text == document.text


def test_largest_strategy_controls_budget_and_output_is_reserved(tokenizer):
    document = plain_document("word " * 120)
    overhead = max(count_prompt_tokens(tokenizer, builder(document.filename, "")) for builder in BUILDERS.values())
    chunks = chunk_document(document, tokenizer, context_window=overhead + 180,
                            max_input_tokens=10000, max_new_tokens=100,
                            chunk_size_tokens=200, overlap_tokens=10)
    assert len(chunks) > 1
    for chunk in chunks:
        for prompt in build_chunk_prompts(chunk).values():
            assert count_prompt_tokens(tokenizer, prompt) <= overhead + 80
    assert_exact_coverage(document, chunks)


def test_optional_suffix_is_budgeted_without_replacing_base_prompts(tokenizer):
    document = plain_document("1.1 Protect the Docker daemon.\n" * 20)
    config = options(tokenizer, suffix=RETRY_SUFFIX)
    chunks = chunk_document(document, tokenizer, **config)
    for chunk in chunks:
        for suffix in ("", RETRY_SUFFIX):
            for prompt in build_chunk_prompts(chunk, prompt_suffix=suffix).values():
                assert count_prompt_tokens(tokenizer, prompt) <= config["max_input_tokens"]
    assert_exact_coverage(document, chunks)


def test_directive_catalog_is_included_in_each_strategy_token_budget(tokenizer):
    document = plain_document("\n".join(
        f"3.{number} Ensure container log files are protected. (Manual)"
        for number in range(1, 9)
    ))
    config = options(tokenizer, size=200, overlap=0, suffix=RETRY_SUFFIX)
    chunks = chunk_document(document, tokenizer, **config)
    assert_exact_coverage(document, chunks)
    for chunk in chunks:
        for prompt in build_chunk_prompts(chunk, prompt_suffix=RETRY_SUFFIX).values():
            assert "Complete source directive quotations eligible for extraction:" in prompt
            assert count_prompt_tokens(tokenizer, prompt) <= config["max_input_tokens"]
            assert count_prompt_tokens(tokenizer, prompt) + config["max_new_tokens"] <= config["context_window"]


def test_insufficient_instruction_budget_fails_explicitly(tokenizer):
    with pytest.raises(ExtractionError, match="prompt instructions require"):
        chunk_document(plain_document("requirement"), tokenizer, context_window=300,
                       max_input_tokens=200, max_new_tokens=100)


def test_output_cannot_consume_entire_context(tokenizer):
    with pytest.raises(ExtractionError, match="no context room"):
        chunk_document(plain_document("requirement"), tokenizer, context_window=100, max_new_tokens=100)


@pytest.mark.parametrize("text", ["", " \n\t"])
def test_empty_document_rejected(tokenizer, text):
    with pytest.raises(ExtractionError, match="without text"):
        chunk_document(plain_document(text), tokenizer, **options(tokenizer))


@pytest.mark.parametrize("change", [
    {"chunk_size_tokens": 0}, {"overlap_tokens": -1}, {"overlap_tokens": 120},
    {"overlap_tokens": True}, {"overlap_tokens": 1.5}, {"max_input_tokens": 0},
    {"max_new_tokens": -1}, {"context_window": True},
])
def test_invalid_limits_rejected(tokenizer, change):
    config = options(tokenizer)
    config.update(change)
    with pytest.raises(ValueError):
        chunk_document(plain_document("requirement"), tokenizer, **config)


def test_chunk_smaller_than_one_unicode_character_fails_without_skipping(tokenizer):
    config = options(tokenizer, size=1, overlap=0)
    with pytest.raises(ExtractionError, match="No content was silently skipped"):
        chunk_document(plain_document("🙂"), tokenizer, **config)


def test_chunk_plans_are_deterministic(tokenizer):
    document = document_from_pages("1.1 Check settings.\n" * 40)
    config = options(tokenizer)
    assert chunk_document(document, tokenizer, **config) == chunk_document(document, tokenizer, **config)


def test_overlap_shrinks_when_prompt_overhead_leaves_tiny_chunks(tokenizer):
    document = plain_document("x" * 100)
    overhead = max(count_prompt_tokens(tokenizer, builder(document.filename, "")) for builder in BUILDERS.values())
    chunks = chunk_document(document, tokenizer, context_window=overhead + 110,
                            max_input_tokens=overhead + 10, max_new_tokens=100,
                            chunk_size_tokens=200, overlap_tokens=64)
    # A ten-token effective chunk must not repeat nine tokens at each step.
    assert len(chunks) <= 20
    assert_exact_coverage(document, chunks)


def test_planning_and_all_strategies_use_same_model_instance(model_dependencies):
    runner = GemmaModel(ModelConfig(max_input_tokens=4096, max_new_tokens=100)).load()
    documents = [document_from_pages("1.1 Restrict access."), document_from_pages("2.1 Enable logging.")]
    for document in documents:
        chunks = chunk_document(document, runner.tokenizer,
                                context_window=runner.context_window,
                                max_input_tokens=runner.config.max_input_tokens,
                                max_new_tokens=runner.config.max_new_tokens)
        for chunk in chunks:
            for prompt in build_chunk_prompts(chunk).values():
                assert runner.generate(prompt).text == '{"elements":[]}'
    assert model_dependencies.model.generate.call_count == 6
    model_dependencies.transformers.AutoModelForCausalLM.from_pretrained.assert_called_once()


@pytest.mark.parametrize('limit', [1, 2, 4])
def test_dense_checklist_is_split_without_omitting_text(tokenizer, limit):
    from src.task1.chunking import NUMBERED_RECOMMENDATION
    document = document_from_pages(''.join(
        f'3.{i} Ensure configuration {i} is restricted.\nDetails continued here.\n\n'
        for i in range(1, 26)
    ))
    chunks = chunk_document(document, tokenizer, max_recommendations=limit,
                            **options(tokenizer, size=2000, overlap=30))
    assert len(chunks) >= 25 // limit
    assert all(len(NUMBERED_RECOMMENDATION.findall(c.text)) <= limit for c in chunks)
    assert_exact_coverage(document, chunks)


def test_overlap_does_not_start_midword_in_checklist(tokenizer):
    document = document_from_pages(''.join(
        f'5.{i} Ensure container resource {i} is restricted (Manual)\n\n'
        for i in range(1, 15)
    ))
    chunks = chunk_document(document, tokenizer, max_recommendations=4,
                            **options(tokenizer, size=400, overlap=17))
    assert_exact_coverage(document, chunks)
    for chunk in chunks[1:]:
        assert chunk.start == 0 or document.text[chunk.start - 1].isspace()
        assert not chunk.text.startswith('ual)')
