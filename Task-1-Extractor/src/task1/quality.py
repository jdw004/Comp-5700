"""Conservative source-evidence checks for LLM-selected requirements and KDEs.

This module validates model output; it does not discover KDEs or generate model
results. Complete directive boundaries and lexical association evidence are a
fail-closed acceptance policy, not a claim of general natural-language reasoning.
"""
from dataclasses import dataclass
from collections.abc import Iterator
import re
import unicodedata


VALIDATION_VERSION = 7
ACTIONS = frozenset('ensure restrict audit protect keep set disable enable use limit configure '
                    'remove create retain require prevent avoid run mount encrypt authenticate '
                    'authorize enforce install update verify check review monitor rotate store '
                    'grant deny allow prohibit separate secure apply maintain assign specify '
                    'implement reserve drop bind scan rebuild validate do add follow start '
                    'stop restart pass map override manage initialize execute revoke sign copy'.split())
NUMBER = re.compile(r'^(\d+(?:\.\d+)+(?:[.)])?|\d+[.)])\s+(.*)$')
ASSESSMENT = re.compile(r'\s*\((?:Manual|Automated|Scored|Not Scored)\)\s*$', re.I)
SECTION = re.compile(r'^(Profile Applicability|Description|Rationale|Impact|Audit|Remediation|'
                     r'Default Value|References|CIS Controls|Additional Information)\s*:', re.I)
PAGE = re.compile(r'^(?:\[Page \d+\]|Page \d+|Internal Only - General)$', re.I)
CONTINUATION = re.compile(r'^(?:unless|except|only|provided|providing|subject to|as long as|'
                          r'if|when|where|without|with|and|or|but|for|to)\b', re.I)
INCOMPLETE_END = frozenset('a an the to of for from with by as than and or that which '
                           'is are be been being not more less at into within'.split())
MODAL = re.compile(r'\b(?:must|shall|should)\s+(?:not\s+)?([a-z]+)\b', re.I)
TECHNICAL = re.compile(r'`[^`]+`|(?<!\w)(?:/[^\s,;()]+|--[\w-]+(?:=[^\s,;()]+)?)|'
                       r'\b[\w.-]+:[\w.-]+\b')
# Docker is the document domain, not sufficient evidence of a particular entity.
NAME_STOPWORDS = frozenset('docker the a an of for to in on and or its'.split())
WORD_FORMS = {'dir': 'directory', 'config': 'configuration', 'owned': 'ownership',
              'owner': 'ownership', 'privileged': 'privilege',
              'scanned': 'scan', 'scanning': 'scan', 'rebuilt': 'rebuild',
              'rebuilding': 'rebuild', 'bound': 'bind', 'binding': 'bind',
              'auditing': 'audit', 'autolock': 'auto lock',
              'readonly': 'read only', 'rootfs': 'root file system',
              'filesystem': 'file system', 'sshd': 'ssh daemon',
              'apparmor': 'app armor'}
PREDICATE = re.compile(r'\b(?:is|are|was|were|has|have|must|shall|should)\b', re.I)
VALUE_LEAD_IN = re.compile(r'(?:for example|as below|as follows|command below|'
                          r'following command|information below|options below|'
                          r'configuration\s+included)\s*[:,.]?$', re.I)
AMBIGUOUS_ACTIONS = frozenset({'audit', 'mount', 'run', 'set', 'use', 'limit', 'update', 'review', 'scan'})
EXAMPLE_PREFIX = re.compile(r'^For example[:,]\s+', re.I)
QUALIFICATION = re.compile(r'\b(?:if|when|unless|except|only|provided|providing|subject to|as long as|without)\b', re.I)


def normalized_text(text: str) -> str:
    return ' '.join(unicodedata.normalize('NFC', text).split())


def directive_body(text: str) -> str:
    match = NUMBER.match(text)
    return ASSESSMENT.sub('', match.group(2) if match else text).strip()


def actionable(text: str) -> bool:
    """Recognize explicit controls, excluding deictic explanations and cut tails."""
    body = re.sub(r'^Then,?\s+', '', directive_body(text), flags=re.I)
    words = re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", body)
    # Inspect the actual final token: a number, path or quoted technical value
    # must not disappear and leave the preceding word (e.g. "to") as the tail.
    tail = body.split()[-1].rstrip('.,;!?').casefold() if body.split() else ''
    if len(words) < 2 or tail in INCOMPLETE_END:
        return False
    if body.endswith(('?', ':')) or VALUE_LEAD_IN.search(body) or re.match(r'^(?:(?:use|audit|set|limit) of|by default|for example)\b', body, re.I):
        return False
    # These subjects refer to audit output/prose, not an explicit controlled entity.
    if words[0].lower() in {'this', 'that', 'it', 'these', 'those'}:
        return False
    if words[0].lower() in AMBIGUOUS_ACTIONS:
        finite = re.search(r'\b(?:is|are|was|were|has|have|allows?|provides?|describes?)\b', body, re.I)
        if finite and not re.search(r'\b(?:that|which|to)\b', body[:finite.start()], re.I):
            return False  # "Mount propagation mode allows ..." is descriptive
    if words[0].lower() in ACTIONS:
        return True
    if words[0].lower() in {'if', 'when', 'unless'} and ',' in body:
        consequent = body.split(',', 1)[1].strip().split()
        if consequent and consequent[0].lower() in ACTIONS:
            return True
    modal = MODAL.search(body)
    if modal and modal.start() > 0 and body[:modal.start()].split()[-1].casefold() in {'it', 'this', 'that', 'they', 'these', 'those'}:
        return False
    return bool(modal and modal.start() > 0 and
                (modal.group(1).lower() in ACTIONS or modal.group(1).lower() in {'be', 'have'}))


def _page_continuation_lines(source: str) -> Iterator[tuple[str, bool]]:
    """Join visible page continuations; flag uncertain tails for rejection.

    Ignore only known page markers/footers and their surrounding empty lines.
    A fresh numbered recommendation or section is never joined. An unfinished
    tail facing such a boundary (or missing page text) is not accepted alone.
    """
    lines = [line.strip() for line in source.splitlines()]
    removed: set[int] = set()
    uncertain: set[int] = set()
    for index, line in enumerate(lines):
        if not PAGE.fullmatch(line):
            continue
        left, right = index - 1, index + 1
        while left >= 0 and (not lines[left] or PAGE.fullmatch(lines[left])):
            left -= 1
        while right < len(lines) and (not lines[right] or PAGE.fullmatch(lines[right])):
            right += 1
        if left < 0:
            continue
        closed = bool(ASSESSMENT.search(lines[left]) or re.search(r'[.!?][\"\')]*$', lines[left]))
        next_line = lines[right] if right < len(lines) else ''
        missing_page = sum(bool(re.fullmatch(r'\[Page \d+\]', item))
                           for item in lines[left + 1:right]) > 1
        new_unit = not next_line or NUMBER.match(next_line) or SECTION.match(next_line)
        if missing_page or new_unit:
            if not closed or (next_line and CONTINUATION.match(next_line)):
                uncertain.add(left)
        elif CONTINUATION.match(next_line) or not closed:
            removed.update(range(left + 1, right))
    for index, line in enumerate(lines):
        if index not in removed:
            yield line, index in uncertain


def _units(source: str) -> Iterator[str]:
    """Retain full wrapped titles and paragraph/sentence directive boundaries.

    Audit and rationale sections are not normative evidence. Explicit controls
    within Description and Remediation are eligible, along with numbered titles. Page
    continuations retain qualifications; uncertain page tails are rejected.
    """
    mode = ''
    lines: list[str] = []
    uncertain_tail = False

    def flush() -> list[str]:
        nonlocal uncertain_tail
        if not lines:
            return []
        block = normalized_text(' '.join(lines))
        lines.clear()
        if uncertain_tail:
            uncertain_tail = False
            return []
        numbered = NUMBER.match(block)
        if mode not in {'', 'description', 'remediation'} and not (numbered and ASSESSMENT.search(block)):
            return []
        if re.search(r'\.{3,}\s*\d+\s*$', block):  # table-of-contents locator
            return []
        candidates = [block]
        if not numbered:
            parts = re.split(r'(?<=[.!?])\s+(?=[A-Z])', block)
            # A later exception can qualify an earlier control even when an
            # explanatory sentence sits between them. Keep that whole scope.
            if any(CONTINUATION.match(part) for part in parts[1:]):
                scoped = [block] if actionable(parts[0]) and actionable(block) else []
                # A complete command in an unconditional source example is also
                # a usable quotation. Never detach it from an earlier condition
                # or a later qualification. The model must still select it.
                if (scoped and len(parts) == 2 and EXAMPLE_PREFIX.match(parts[1])
                        and not QUALIFICATION.search(parts[0])):
                    example = EXAMPLE_PREFIX.sub('', parts[1], count=1)
                    if actionable(example):
                        scoped.append(example)
                return scoped
            sentences: list[str] = []
            for sentence in parts:
                if sentences and CONTINUATION.match(sentence):
                    sentences[-1] += ' ' + sentence
                else:
                    sentences.append(sentence)
            # Do not promote a mixed explanatory paragraph just because a modal
            # appears later in it. Retain its complete actionable sentences.
            candidates = ([block] if all(actionable(s) for s in sentences) else []) + sentences
        return [candidate for candidate in dict.fromkeys(candidates) if actionable(candidate)]

    for line, uncertain in _page_continuation_lines(source):
        section = SECTION.match(line)
        if not line and lines and (lines[-1].endswith(':') or VALUE_LEAD_IN.search(normalized_text(' '.join(lines)))):
            continue  # the following command/value is part of this instruction
        if not line or section or PAGE.fullmatch(line):
            yield from flush()
            if section:
                mode = section.group(1).lower()
            continue
        if NUMBER.match(line):
            yield from flush()
        lines.append(line)
        uncertain_tail |= uncertain
    yield from flush()


def _words(text: str) -> set[str]:
    text = re.sub(r'([a-z])([A-Z])', r'\1 \2', text)
    words = re.findall(r'[^\W_]+', text.casefold())
    result = set()
    for word in words:
        if word in WORD_FORMS:
            result.update(WORD_FORMS[word].split())
            continue
        if word.endswith('ies') and len(word) > 4:
            word = word[:-3] + 'y'
        elif word.endswith('s') and not word.endswith(('ss', 'us')) and len(word) > 3:
            word = word[:-1]
        result.update(WORD_FORMS.get(word, word).split())
    return result


def _associated(name: str, requirement: str) -> bool:
    """Require every meaningful name token locally; no document-wide overlap."""
    if re.fullmatch(r'[\d.]+', name):
        return False
    if PREDICATE.search(TECHNICAL.sub('', name)):
        return False  # "secrets are not stored ..." is a clause, not an entity
    words = re.findall(r"[A-Za-z]+", name)
    if words and words[0].casefold() in ACTIONS - AMBIGUOUS_ACTIONS:
        # Instruction lead-ins ending in ':' are deliberately not actionable
        # requirements, but still cannot serve as entity names. Preserve
        # standalone uppercase Dockerfile instruction names such as COPY/ADD.
        if name.rstrip().endswith(':') or (len(words) == 1 and name.strip() not in {'ADD', 'COPY'}):
            return False
    if re.match(r'^(?:sudo\s+)?(?:chmod|chown|chgrp)\s+', name, re.I):
        return False  # a full shell command is not the resource it changes
    if actionable(name):
        # "Audit logs" can be a noun phrase in "Retain audit logs ...".
        # Require that ambiguous phrase locally as an object, not the control's
        # leading action, a modal clause, or an entire copied instruction.
        phrase = normalized_text(name).rstrip('.,;!?').casefold()
        body = directive_body(requirement).casefold()
        match = re.search(r'(?<!\w)' + re.escape(phrase) + r'(?!\w)', body)
        before = body[:match.start()].split() if match else []
        if (not before or MODAL.search(name) or CONTINUATION.match(name)
                or before[-1] in {'not', 'to', 'must', 'shall', 'should'}):
            return False
    for token in TECHNICAL.findall(name):
        literal = token.strip('`').rstrip('.,:')
        if not re.search(r'(?<![\w/.-])' + re.escape(literal) + r'(?![\w/-]|\.(?=\w))', requirement):
            return False  # preserve paths, flags and quoted identifier case
    identity = _words(name) - NAME_STOPWORDS
    evidence = _words(directive_body(requirement))
    # An explicit prohibition on exposing a resource controls access to it.
    # This one-way relation does not equate access with ownership/permissions.
    if {'expose', 'exposed'} & evidence:
        evidence.add('access')
    return bool(identity) and identity <= evidence


@dataclass(frozen=True)
class QualityDecision:
    requirement: str | None
    reason: str


class RequirementValidator:
    """Index source directive units once, then validate individual associations.

    A quote may omit a source identifier or assessment label only if its ENTIRE
    directive body matches a unique source unit. Acceptance restores that unit,
    including the existing identifier; partial bodies are never expanded.
    """

    def __init__(self, source: str):
        if not isinstance(source, str):
            raise TypeError('source must be a string.')
        self.source = normalized_text(source)
        self.units: dict[str, set[str]] = {}
        for unit in _units(source):
            numbered = NUMBER.match(unit)
            without_id = numbered.group(2) if numbered else unit
            for variant in {unit, without_id, ASSESSMENT.sub('', unit).strip(), directive_body(unit)}:
                self.units.setdefault(variant, set()).add(unit)

    def assess(self, name: str, requirement: str) -> QualityDecision:
        if not isinstance(name, str) or not name.strip():
            return QualityDecision(None, 'invalid-kde-name')
        if not isinstance(requirement, str) or not requirement.strip():
            return QualityDecision(None, 'invalid-requirement')
        quote = normalized_text(requirement)
        candidates = self.units.get(quote, set())
        if not candidates:
            reason = ('incomplete-or-nonactionable' if quote in self.source else 'unsupported-quotation')
            return QualityDecision(None, reason)
        if len(candidates) != 1:
            return QualityDecision(None, 'ambiguous-source-directive')
        canonical = next(iter(candidates))
        if not _associated(normalized_text(name), canonical):
            return QualityDecision(None, 'unsupported-kde-association')
        return QualityDecision(canonical, 'accepted')

    @property
    def directives(self) -> tuple[str, ...]:
        """Complete source quotations available to the model; no KDEs are inferred."""
        return tuple(sorted({unit for candidates in self.units.values() for unit in candidates}))
