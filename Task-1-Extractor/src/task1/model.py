"""Reusable local inference for the mandatory Gemma instruction checkpoint.

Importing this module does not import torch/transformers or download weights.
Create one GemmaModel per execution and reuse it for both documents and all prompts.
"""
from dataclasses import dataclass
import logging
from pathlib import Path
from threading import RLock
from typing import Any, Protocol

from .schemas import MODEL_ID, ExtractionError

LOGGER = logging.getLogger(__name__)


class RepetitionGuard:
    """Stop long exact token loops without banning repeated JSON keys or quotes.

    Inspect generated tokens only, every 16 tokens. Three consecutive copies of
    a 16..256 token sequence indicate a loop, not a valid complete extraction.
    A stopped response must be retried/rejected, never repaired into success.
    """

    def __init__(self, input_length: int) -> None:
        self.input_length = input_length
        self.triggered = False

    def __call__(self, input_ids: Any, scores: Any = None, **kwargs: Any) -> bool:
        count = len(input_ids[0]) - self.input_length
        if count < 48 or count % 16:
            return False
        tail = input_ids[0][max(self.input_length, len(input_ids[0]) - 768):]
        tokens = tail.tolist() if hasattr(tail, "tolist") else list(tail)
        for width in range(16, min(256, len(tokens) // 3) + 1):
            if tokens[-width:] == tokens[-2 * width:-width] == tokens[-3 * width:-2 * width]:
                self.triggered = True
                return True
        return False


class ModelError(ExtractionError):
    """Model setup, context, or inference failed; no substitute output is returned."""


class ChatTokenizer(Protocol):
    """The subset of the Hugging Face tokenizer API used by chunk planning."""

    def encode(self, text: str, *, add_special_tokens: bool) -> list[int]: ...

    def apply_chat_template(self, messages: list[dict[str, str]], **kwargs: Any) -> Any: ...


def positive_integer(value: int, name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer.")


def chat_messages(prompt: str) -> list[dict[str, str]]:
    """Gemma's text-only interface uses a user message and generation marker."""
    if not isinstance(prompt, str):
        raise TypeError("prompt must be a string.")
    return [{"role": "user", "content": prompt}]


def count_prompt_tokens(tokenizer: ChatTokenizer, prompt: str) -> int:
    """Count the complete chat input, including special tokens; never truncate."""
    return len(tokenizer.apply_chat_template(
        chat_messages(prompt), tokenize=True, add_generation_prompt=True,
    ))


@dataclass(frozen=True)
class ModelConfig:
    model_id: str = MODEL_ID
    device: str = "auto"
    max_input_tokens: int = 4096
    max_new_tokens: int = 1024
    cache_dir: str | Path | None = None
    local_files_only: bool = False
    repetition_penalty: float = 1.05
    constrain_json: bool = True

    def __post_init__(self) -> None:
        if self.model_id != MODEL_ID:
            raise ValueError(f"Task 1 requires exactly {MODEL_ID}.")
        if self.device not in {"auto", "cuda", "mps", "cpu"}:
            raise ValueError("device must be auto, cuda, mps, or cpu.")
        positive_integer(self.max_input_tokens, "max_input_tokens")
        positive_integer(self.max_new_tokens, "max_new_tokens")
        if isinstance(self.repetition_penalty, bool) or not isinstance(self.repetition_penalty, (int, float)) or not 1 <= self.repetition_penalty <= 2:
            raise ValueError("repetition_penalty must be a number from 1 to 2.")
        if not isinstance(self.constrain_json, bool):
            raise ValueError("constrain_json must be a boolean.")


@dataclass(frozen=True)
class GenerationResult:
    """A real response plus diagnostics for later logging and parsing layers."""

    text: str
    prompt: str
    rendered_prompt: str
    input_tokens: int
    output_tokens: int
    finish_reason: str  # eos, length, repetition, or stopped


class GemmaModel:
    """Lazy, idempotent model loading with serialized generation on one device.

    ``load()``, token counting, and repeated ``generate()`` calls reuse the same
    weights and tokenizer. Separate instances are independent; there is no global
    model cache. Instantiate once and pass that instance to callers.
    """

    def __init__(self, config: ModelConfig | None = None) -> None:
        self.config = config or ModelConfig()
        self._lock = RLock()
        self._model: Any = None
        self._tokenizer: Any = None
        self._torch: Any = None
        self._device = ""
        self._context_window = 0
        self._json_grammar: Any = None

    def load(self) -> "GemmaModel":
        """Load the real checkpoint once, or raise actionable setup instructions."""
        with self._lock:
            if self._model is not None:
                return self
            try:
                import torch
                from transformers import AutoModelForCausalLM, AutoTokenizer
            except (ImportError, OSError) as exc:
                raise ModelError(
                    "Gemma dependencies are missing or incompatible. Activate your project "
                    "virtual environment and run: python -m pip install -r requirements.txt "
                    "(requires PyTorch and transformers >=4.50)."
                ) from exc

            device = self.config.device
            if device == "auto":
                device = "cuda" if torch.cuda.is_available() else (
                    "mps" if torch.backends.mps.is_available() else "cpu"
                )
            if device == "cuda" and not torch.cuda.is_available():
                raise ModelError("CUDA was requested but is unavailable. Choose auto or cpu.")
            if device == "mps" and not torch.backends.mps.is_available():
                raise ModelError("MPS was requested but is unavailable. Choose auto or cpu.")
            # Conservative fp32 on CPU/MPS avoids half-precision compatibility and
            # overflow issues. CUDA can use bf16 when supported, otherwise fp16.
            dtype = torch.float32
            if device == "cuda":
                dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16

            options = {
                "cache_dir": str(self.config.cache_dir) if self.config.cache_dir is not None else None,
                "local_files_only": self.config.local_files_only,
                "trust_remote_code": False,
            }
            LOGGER.info("Loading %s on %s (%s)", MODEL_ID, device, dtype)
            try:
                source = MODEL_ID
                if self.config.local_files_only:
                    # Some Transformers versions request tokenizer metadata even
                    # with local_files_only. A cached snapshot path prevents it.
                    from huggingface_hub import snapshot_download
                    source = snapshot_download(MODEL_ID, cache_dir=options["cache_dir"], local_files_only=True)
                tokenizer = AutoTokenizer.from_pretrained(source, **options)
                model = AutoModelForCausalLM.from_pretrained(
                    source, torch_dtype=dtype, **options,
                )
                model.to(device)
                model.eval()
            except (OSError, RuntimeError, ValueError) as exc:
                # Do not embed raw HTTP errors, URLs or environment values in user
                # messages: authentication tokens must never be logged here.
                raise ModelError(
                    f"Unable to load {MODEL_ID} on {device} ({type(exc).__name__}). "
                    "For gated/401/403 access, accept the license at "
                    "https://huggingface.co/google/gemma-3-1b-it and authenticate using "
                    "`hf auth login` with an authorized read token (or set HF_TOKEN privately). "
                    "For download/cache errors, check network access, free disk space, "
                    "cache-directory permissions, and local_files_only=False for the first download. "
                    "For device or memory failures, use device='cpu' or free device memory. "
                    "No alternate model was loaded."
                ) from exc

            context = getattr(model.config, "max_position_embeddings", None)
            if not isinstance(context, int) or isinstance(context, bool) or context <= 0:
                raise ModelError("Checkpoint configuration is missing a valid max_position_embeddings.")
            tokenizer_limit = getattr(tokenizer, "model_max_length", None)
            if isinstance(tokenizer_limit, int) and 0 < tokenizer_limit < 1_000_000_000:
                context = min(context, tokenizer_limit)
            if self.config.max_new_tokens >= context:
                raise ModelError(f"max_new_tokens must be less than the {context}-token context window.")
            # Publish the loaded state only after all setup and validation succeeds.
            self._torch, self._tokenizer, self._model = torch, tokenizer, model
            self._device, self._context_window = device, context
            return self

    @property
    def tokenizer(self) -> ChatTokenizer:
        self.load()
        return self._tokenizer

    @property
    def context_window(self) -> int:
        self.load()
        return self._context_window

    @property
    def device(self) -> str:
        self.load()
        return self._device

    @property
    def input_token_limit(self) -> int:
        return min(self.config.max_input_tokens, self.context_window - self.config.max_new_tokens)

    def count_prompt_tokens(self, prompt: str) -> int:
        return count_prompt_tokens(self.tokenizer, prompt)

    def generate(self, prompt: str, *, max_new_tokens: int | None = None) -> GenerationResult:
        """Generate greedily, rejecting oversized input instead of truncating it.

        A per-call output limit overrides the configured default. Re-plan chunks
        if increasing it. A length-limited response is returned with an explicit
        finish_reason='length'; it is never presented as a complete extraction.
        """
        messages = chat_messages(prompt)
        if not prompt.strip():
            raise ValueError("prompt must not be empty.")
        output_limit = self.config.max_new_tokens if max_new_tokens is None else max_new_tokens
        positive_integer(output_limit, "max_new_tokens")
        with self._lock:
            self.load()
            if output_limit >= self._context_window:
                raise ModelError("max_new_tokens leaves no room for input in the context window.")
            try:
                rendered = self._tokenizer.apply_chat_template(
                    messages, tokenize=False, add_generation_prompt=True,
                )
                inputs = self._tokenizer.apply_chat_template(
                    messages, tokenize=True, add_generation_prompt=True,
                    return_dict=True, return_tensors="pt",
                )
                input_length = inputs["input_ids"].shape[-1]
                limit = min(self.config.max_input_tokens, self._context_window - output_limit)
                if input_length > limit:
                    raise ModelError(
                        f"Prompt contains {input_length} tokens; input budget is {limit}. "
                        "Split the document into smaller chunks; input was not truncated."
                    )
                inputs = inputs.to(self._device)
                from transformers import StoppingCriteriaList
                guard = RepetitionGuard(input_length)
                processors = []
                if self.config.constrain_json:
                    from .json_decoding import JsonTokenGrammar
                    if self._json_grammar is None:
                        eos = self._model.generation_config.eos_token_id
                        self._json_grammar = JsonTokenGrammar(
                            self._tokenizer, list(eos) if isinstance(eos, (list, tuple)) else [eos],
                        )
                    processors.append(self._json_grammar.processor(input_length))
                with self._torch.inference_mode():
                    sequences = self._model.generate(
                        **inputs, max_new_tokens=output_limit, do_sample=False, num_beams=1,
                        num_return_sequences=1, return_dict_in_generate=False,
                        repetition_penalty=self.config.repetition_penalty,
                        stopping_criteria=StoppingCriteriaList([guard]),
                        logits_processor=processors,
                        top_p=1.0, top_k=0, temperature=1.0,
                    )
                generated = sequences[0][input_length:]
                text = self._tokenizer.decode(generated, skip_special_tokens=True)
                count = len(generated)
                eos = getattr(self._model.generation_config, "eos_token_id", None)
                eos_ids = set(eos if isinstance(eos, (list, tuple)) else [eos])
                last_token = int(generated[-1]) if count else None
                reason = "repetition" if guard.triggered else "eos" if count and last_token in eos_ids else (
                    "length" if count >= output_limit else "stopped"
                )
                if reason == "length":
                    LOGGER.warning("Gemma reached max_new_tokens=%d; response may be incomplete.", output_limit)
                return GenerationResult(text, prompt, rendered, input_length, count, reason)
            except ModelError:
                raise
            except (RuntimeError, ValueError, OSError) as exc:
                raise ModelError(
                    f"Gemma inference failed on {self._device} ({type(exc).__name__}). "
                    "Check framework versions and tokenizer chat-template support. For memory "
                    "errors, reduce chunk/input/output limits or use device='cpu'. "
                    "No replacement response was generated."
                ) from exc
