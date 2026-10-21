"""Lossless source slicing within every extraction strategy's actual token budget."""
from bisect import bisect_left, bisect_right
from collections.abc import Callable
from functools import lru_cache
import logging
import re

from .model import ChatTokenizer, count_prompt_tokens, positive_integer
from .prompts import BUILDERS
from .schemas import Chunk, Document, ExtractionError

LOGGER = logging.getLogger(__name__)

# Headings are a boundary preference, not a requirement extraction mechanism.
HEADING = re.compile(
    r"(?m)^[ \t]*(?:\d+(?:\.\d+)*[.)]?[ \t]+\S[^\n]*|"
    r"\#{1,6}[ \t]+[^\n]+|[A-Z][A-Z \t/&-]{3,})[ \t]*$"
)
NUMBERED_RECOMMENDATION = re.compile(r"(?m)^[ \t]*\d+(?:\.\d+)+[.)]?[ \t]+\S")


def build_chunk_prompts(chunk: Chunk, *, prompt_suffix: str = "") -> dict[str, str]:
    """Build all three actual prompts for a planned chunk, without inference."""
    return {
        strategy: builder(chunk.source_filename, chunk.text) + prompt_suffix
        for strategy, builder in BUILDERS.items()
    }


def _fitting_end(start: int, total: int, hint: int, fits: Callable[[int], bool]) -> int:
    """Find a verified fitting prefix without tokenizing the whole remaining PDF.

    Token counts can be slightly nonmonotonic as subword merges change; bisection
    is used only as an optimization, not a claim of maximum packing efficiency.
    Every returned candidate has been explicitly checked.
    """
    low = start
    high = min(total, start + hint)
    while fits(high):
        low = high
        if high == total:
            return high
        high = min(total, start + 2 * (high - start))
    while high - low > 1:
        middle = (low + high) // 2
        if fits(middle):
            low = middle
        else:
            high = middle
    return low


def chunk_document(
    document: Document,
    tokenizer: ChatTokenizer,
    *,
    context_window: int,
    max_input_tokens: int = 4096,
    max_new_tokens: int = 1024,
    chunk_size_tokens: int = 900,
    overlap_tokens: int = 64,
    prompt_suffix: str = "",
    max_recommendations: int = 4,
) -> list[Chunk]:
    """Partition all document text into source slices fitting all three prompts.

    The tokenizer must be the actual loaded model tokenizer in production.
    chunk_size_tokens caps source-only tokens; max_input_tokens caps complete
    chat inputs. Output tokens are reserved within context_window. If a suffix
    is supplied (for example a future retry instruction), both the original and
    suffixed versions must fit. Overlap is capped at half the preceding chunk's
    source tokens to avoid repeating almost all content when prompt overhead
    leaves little space; a warning is emitted if overlap must be dropped entirely.

    Heading/numbered-recommendation boundaries are preferred, then paragraphs,
    lines and words. Oversized unbroken sections split at Unicode character
    boundaries. Slicing the original string avoids lossy token decode/re-encode.
    """
    for name, value in (
        ("context_window", context_window), ("max_input_tokens", max_input_tokens),
        ("max_new_tokens", max_new_tokens), ("chunk_size_tokens", chunk_size_tokens),
        ("max_recommendations", max_recommendations),
    ):
        positive_integer(value, name)
    if isinstance(overlap_tokens, bool) or not isinstance(overlap_tokens, int) or not 0 <= overlap_tokens < chunk_size_tokens:
        raise ValueError("overlap_tokens must be an integer from 0 to chunk_size_tokens - 1.")
    if not isinstance(prompt_suffix, str):
        raise TypeError("prompt_suffix must be a string.")
    text = document.text
    if not text or not text.strip():
        raise ExtractionError(f"{document.filename}: cannot chunk a document without text.")
    budget = min(max_input_tokens, context_window - max_new_tokens)
    if budget <= 0:
        raise ExtractionError("Generated output leaves no context room for the input prompt.")
    suffixes = ("", prompt_suffix) if prompt_suffix else ("",)
    for strategy, builder in BUILDERS.items():
        for suffix in suffixes:
            overhead = count_prompt_tokens(tokenizer, builder(document.filename, "") + suffix)
            if overhead >= budget:
                raise ExtractionError(
                    f"{strategy} prompt instructions require {overhead} tokens; input budget "
                    f"is {budget}. Increase max_input_tokens/context or reduce max_new_tokens."
                )

    headings = [(match.start(), match.group().strip()) for match in HEADING.finditer(text)]
    heading_offsets = [offset for offset, _ in headings]
    recommendation_offsets = [match.start() for match in NUMBERED_RECOMMENDATION.finditer(text)]
    # Page markers are useful boundaries but are not security section titles.
    primary = sorted(set(heading_offsets + [m.start() for m in re.finditer(r"(?m)^\[Page \d+\]", text)]))
    boundaries = [
        primary,
        [match.end() for match in re.finditer(r"\n[ \t]*\n", text)],
        [match.end() for match in re.finditer(r"\n", text)],
        [match.end() for match in re.finditer(r"\s+", text)],
    ]
    chunks: list[Chunk] = []
    start = previous_end = 0
    while start < len(text):
        @lru_cache(maxsize=128)
        def fits(end: int) -> bool:
            count = bisect_left(recommendation_offsets, end) - bisect_left(recommendation_offsets, start)
            if count > max_recommendations:
                return False
            candidate = text[start:end]
            if len(tokenizer.encode(candidate, add_special_tokens=False)) > chunk_size_tokens:
                return False
            return all(
                count_prompt_tokens(tokenizer, builder(document.filename, candidate) + suffix) <= budget
                for builder in BUILDERS.values() for suffix in suffixes
            )

        end = _fitting_end(start, len(text), max(64, chunk_size_tokens * 4), fits)
        if end <= previous_end and start < previous_end:
            LOGGER.warning("%s: dropping overlap at offset %d to make progress.", document.filename, previous_end)
            start = previous_end
            continue
        if end <= start:
            raise ExtractionError(
                f"{document.filename}: no source character fits at offset {start}; "
                "increase the token budget. No content was silently skipped."
            )
        if end < len(text):
            # Avoid tiny fragments just because an early heading happens to fit.
            minimum = max(previous_end + 1, start + max(1, (end - start) // 2))
            for offsets in boundaries:
                index = bisect_right(offsets, end) - 1
                if index >= 0 and offsets[index] >= minimum and fits(offsets[index]):
                    end = offsets[index]
                    break

        first_heading = max(0, bisect_right(heading_offsets, start) - 1)
        last_heading = bisect_left(heading_offsets, end)
        sections = tuple(title for _, title in headings[first_heading:last_heading])
        pages = tuple(page.number for page in document.pages if page.start < end and page.end > start)
        chunks.append(Chunk(
            text[start:end], start, end, pages, sections,
            document.filename, document.input_position,
        ))
        if end == len(text):
            break
        previous_end = end
        if not overlap_tokens:
            start = end
            continue

        overlap_budget = min(
            overlap_tokens,
            len(tokenizer.encode(text[start:end], add_special_tokens=False)) // 2,
        )
        # Locate an exact source suffix with at most overlap_budget. Always move
        # past the old start; if the next prompt cannot add text, drop overlap.
        low, high = start + 1, end
        while low < high:
            middle = (low + high) // 2
            if len(tokenizer.encode(text[middle:end], add_special_tokens=False)) <= overlap_budget:
                high = middle
            else:
                low = middle + 1
        start = low
        # Start overlap at a complete heading/paragraph/line/word when possible.
        # A token-budget suffix can otherwise begin in the middle of '(Manual)'
        # or a path, which the small model may mistake for a new requirement.
        # Moving forward only reduces overlap; the preceding chunk already
        # contains these characters, so source coverage is unchanged.
        for offsets in boundaries:
            index = bisect_left(offsets, start)
            if index < len(offsets) and offsets[index] < end:
                start = offsets[index]
                break
        else:
            start = end
        # The final suffix is independently checked even for unusual tokenizers.
        if len(tokenizer.encode(text[start:end], add_special_tokens=False)) > overlap_budget:
            start = end

    return chunks
