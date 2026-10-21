"""Command-line entry point for the complete Task 1 extractor."""
import argparse
from collections.abc import Sequence
import logging
from pathlib import Path
import sys

from .model import ModelConfig
from .schemas import MODEL_ID, ExtractionError, ExtractionResult


def _positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if number <= 0:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return number


def _nonnegative_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if number < 0:
        raise argparse.ArgumentTypeError("must be zero or a positive integer")
    return number


def _path(value: str) -> Path:
    return Path(value).expanduser()


def build_parser() -> argparse.ArgumentParser:
    """Build arguments without importing PDF/framework dependencies or loading weights."""
    parser = argparse.ArgumentParser(
        prog="python -m src.task1",
        description=(
            "Extract Docker CIS KDEs from exactly two PDFs using google/gemma-3-1b-it "
            "and all three prompt strategies. Writes two YAML files and a TEXT invocation log."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("pdf_paths", metavar="PDF", nargs=2, type=_path,
                        help="two input PDFs, in order; the same PDF may be supplied twice")
    parser.add_argument("--output-dir", type=_path, default=Path("outputs"),
                        help="destination directory; existing target YAML files are refused")
    parser.add_argument("--model-id", choices=[MODEL_ID], default=MODEL_ID,
                        help="required instruction-tuned checkpoint")
    parser.add_argument("--device", choices=["auto", "cuda", "mps", "cpu"], default="auto",
                        help="inference device; auto prefers CUDA, then MPS, then CPU")
    parser.add_argument("--cache-dir", type=_path, help="Hugging Face model cache directory")
    parser.add_argument("--max-input-tokens", type=_positive_int, default=4096,
                        help="maximum complete chat input, including prompt instructions")
    parser.add_argument("--max-new-tokens", type=_positive_int, default=1024,
                        help="maximum response tokens per model invocation")
    parser.add_argument("--chunk-size-tokens", type=_positive_int, default=900,
                        help="maximum source-text tokens per chunk before prompt overhead")
    parser.add_argument("--overlap-tokens", type=_nonnegative_int, default=64,
                        help="maximum repeated source tokens between successive chunks")
    parser.add_argument("--local-files-only", action="store_true",
                        help="use cached model files only; never download weights")
    parser.add_argument("--max-recommendations-per-chunk", type=_positive_int, default=4,
                        help="cap numbered recommendations in dense checklist chunks")
    parser.add_argument("--resume", action="store_true",
                        help="reuse completed invocations in this output directory; settings must match")
    parser.add_argument("--quiet", action="store_true",
                        help="hide INFO progress while retaining warnings and the final summary")
    return parser


def _print_summary(result: ExtractionResult) -> None:
    print(f"Task 1 completed using {result.model_id}")
    for document in result.documents:
        associations = sum(len(element.requirements) for element in document.elements)
        print(
            f"Input {document.document.input_position}: {document.document.filename} | "
            f"pages={len(document.document.pages)} | chunks={len(document.chunks)} | "
            f"KDEs={len(document.elements)} | requirement associations={associations}"
        )
        print(f"YAML: {document.yaml_path}")
    print(f"LLM log: {result.log_path}")
    print(f"Checkpoint: {result.checkpoint_path}")
    print(f"Model invocations: {len(result.records)}; retries: {sum(r.attempt > 1 for r in result.records)}")
    print(
        f"Tokens: input={sum(r.input_tokens or 0 for r in result.records)}; "
        f"generated={sum(r.output_tokens or 0 for r in result.records)}"
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Run the real pipeline. Runtime failures return 1; argparse uses exit code 2."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.overlap_tokens >= args.chunk_size_tokens:
        parser.error("--overlap-tokens must be smaller than --chunk-size-tokens")
    logging.basicConfig(level=logging.WARNING if args.quiet else logging.INFO,
                        format="%(levelname)s %(message)s")
    logging.getLogger("src.task1").setLevel(logging.WARNING if args.quiet else logging.INFO)

    # Help and argument validation work even before dependencies are installed.
    try:
        from .pdf import validate_and_extract_pdfs
        from .extractor import ExtractionRunError, extract_kdes_with_gemma
    except ImportError as exc:
        print(
            f"ERROR: Task 1 dependency could not be imported ({exc.name or 'unknown module'}). "
            "Activate your virtual environment and run: python -m pip install -r requirements.txt",
            file=sys.stderr,
        )
        return 1

    try:
        documents = validate_and_extract_pdfs(args.pdf_paths)
        config = ModelConfig(
            model_id=args.model_id, device=args.device, cache_dir=args.cache_dir,
            max_input_tokens=args.max_input_tokens, max_new_tokens=args.max_new_tokens,
            local_files_only=args.local_files_only,
        )
        result = extract_kdes_with_gemma(
            documents, model_config=config, output_dir=args.output_dir,
            chunk_size_tokens=args.chunk_size_tokens, overlap_tokens=args.overlap_tokens,
            max_recommendations=args.max_recommendations_per_chunk, resume=args.resume,
        )
        if not result.complete:
            raise ExtractionError("Extraction did not complete; outputs cannot be reported as successful.")
    except ExtractionRunError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        if exc.partial_result.log_path is not None:
            print(f"Retained LLM log: {exc.partial_result.log_path}", file=sys.stderr)
        print(f"Retained invocation records: {len(exc.records)}", file=sys.stderr)
        return 1
    except (ExtractionError, OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("ERROR: Extraction interrupted. Any completed invocation records remain in the output log.", file=sys.stderr)
        return 130
    _print_summary(result)
    return 0
