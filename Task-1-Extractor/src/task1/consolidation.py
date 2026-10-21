"""Conservative, deterministic KDE consolidation without semantic guessing."""
from collections.abc import Iterable
from collections import Counter
import logging
import re
import unicodedata

from .schemas import Element
from .quality import RequirementValidator

LOGGER = logging.getLogger(__name__)
# Schema labels are not names of Docker security entities. Do not turn a
# copied placeholder into a canonical KDE or guess a replacement name.
PLACEHOLDER_NAMES = frozenset({"kde", "kde name", "example kde", "element name"})


def _whitespace_key(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split())


def normalize_kde_name(name: str) -> str:
    """Fold prose case/whitespace, retaining punctuation and technical token case.

    Prose underscores are word separators and possessive 's is grammatical.
    Paths, command-line flags, and backtick-quoted identifiers retain their exact
    spelling. No synonym, stemming, singularization or fuzzy matching is used.
    """
    name = _whitespace_key(name)
    tokens = re.findall(r"`[^`]*`|\S+", name)
    return " ".join(" ".join(
        token if "/" in token or token.startswith(("-", "`")) else
        re.sub(r"(?<=\w)['’]s\b", '', token.casefold()).replace('_', ' ')
        for token in tokens
    ).split())


def consolidate_kdes(elements: Iterable[Element], *, source_text: str | None = None) -> tuple[Element, ...]:
    """Merge only identical normalized names and whitespace-equivalent requirements.

    Requirements are compared case-sensitively, preserving identifiers, paths,
    values and flags. One original string is retained verbatim: the lexicographically
    smallest variant, making results independent of strategy/chunk arrival order.
    Names use the smallest whitespace-cleaned original variant for display.

    If source_text is supplied, require complete actionable source units and local
    evidence for each KDE's resource/setting words. Unique full-body matches may
    restore the existing source identifier and assessment label. Fragments are
    never expanded. Without source_text this is only a deterministic merger;
    production always supplies source_text. See quality.py for the conservative
    acceptance policy and its limitations.
    """
    if source_text is not None and not isinstance(source_text, str):
        raise TypeError("source_text must be a string or None.")
    validator = RequirementValidator(source_text) if source_text is not None else None
    rejected: Counter[str] = Counter()
    groups: dict[str, tuple[set[str], dict[str, str]]] = {}
    invalid_elements = invalid_requirements = 0
    for element in elements:
        if (
            not isinstance(element, Element)
            or not isinstance(element.name, str) or not element.name.strip()
            or normalize_kde_name(element.name) in PLACEHOLDER_NAMES
            or not isinstance(element.requirements, (tuple, list))
        ):
            invalid_elements += 1
            continue
        requirements: dict[str, str] = {}
        for requirement in element.requirements:
            if not isinstance(requirement, str) or not requirement.strip():
                invalid_requirements += 1
                continue
            if validator is not None:
                decision = validator.assess(element.name, requirement)
                if decision.requirement is None:
                    invalid_requirements += 1
                    rejected[decision.reason] += 1
                    LOGGER.debug("Rejected KDE %r / requirement %r: %s",
                                 element.name, requirement, decision.reason)
                    continue
                requirement = decision.requirement
            key = _whitespace_key(requirement)
            requirements[key] = min(requirements.get(key, requirement), requirement)
        if not requirements:
            invalid_elements += 1
            continue
        name = _whitespace_key(element.name)
        names, merged = groups.setdefault(normalize_kde_name(name), (set(), {}))
        names.add(name)
        for key, requirement in requirements.items():
            merged[key] = min(merged.get(key, requirement), requirement)
    if invalid_elements or invalid_requirements:
        LOGGER.warning(
            "Consolidation excluded %d empty/invalid KDEs and %d invalid or unsupported requirements; quality=%s",
            invalid_elements, invalid_requirements, dict(sorted(rejected.items())),
        )
    return tuple(
        Element(min(names), tuple(requirements[key] for key in sorted(requirements)))
        for _, (names, requirements) in sorted(groups.items())
    )
