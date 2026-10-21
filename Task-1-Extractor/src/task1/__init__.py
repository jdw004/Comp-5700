"""Task 1 PDF extraction, prompts, and structured Gemma extraction.

The PDF dependency is loaded only when its public function is imported, allowing
prompt generation to run using the Python standard library alone.
"""

from typing import TYPE_CHECKING

from .schemas import Document, ExtractionError, ExtractionResult, Page

if TYPE_CHECKING:
    from .extractor import ExtractionRunError, extract_kdes_with_gemma
    from .outputs import write_llm_outputs_log
    from .pdf import validate_and_extract_pdfs

__all__ = [
    "Document", "ExtractionError", "ExtractionResult", "ExtractionRunError", "Page",
    "extract_kdes_with_gemma", "validate_and_extract_pdfs", "write_llm_outputs_log",
]


def __getattr__(name: str):
    if name == "write_llm_outputs_log":
        from .outputs import write_llm_outputs_log

        return write_llm_outputs_log
    if name in {"extract_kdes_with_gemma", "ExtractionRunError"}:
        from .extractor import ExtractionRunError, extract_kdes_with_gemma

        return {
            "extract_kdes_with_gemma": extract_kdes_with_gemma,
            "ExtractionRunError": ExtractionRunError,
        }[name]
    if name == "validate_and_extract_pdfs":
        from .pdf import validate_and_extract_pdfs

        return validate_and_extract_pdfs
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
