"""Guardrails on what the customer sends and on what the customer reads.

    result = check_input(text)     # redact personal data, moderate, block injection and impersonation
    result = check_output(text)    # soften promises, add the estimate sentence, redact again, moderate

Both return a GuardResult: whether the text is allowed, the text to use, and notes on what the guard did.
GUARDRAILS_ENABLED=false switches all of it off. Moderation (OpenAI) fails open: with no key, or if it is down, the
text goes through with a note, because our own outage must not stop customers. The rules below are code, not model
judgement, so they behave the same every time.
"""

import inspect
import logging
import re
import threading
from collections import Counter
from dataclasses import dataclass, field

from guardrails import Guard, OnFailAction
from guardrails.errors import ValidationError
from guardrails.validator_base import FailResult, PassResult, Validator, register_validator

from claim_copilot import config
from claim_copilot.tools import compute_claim_payable

logger = logging.getLogger(__name__)

REFUSAL = "Sorry, we can't process that message. Please rephrase your question about your claim, or contact our claims team."
SAFE_REPLACEMENT = "Sorry, we can't show this answer. Please contact our claims team and they will help with your question."
ESTIMATE_SENTENCE = "This is an estimate; the final amount depends on the insurer's assessment of the actual bills and documents."


@dataclass
class GuardResult:
    allowed: bool  # False: do not use the original text; `text` is the refusal or the safe replacement
    text: str  # the text to use
    notes: list[str] = field(default_factory=list)  # what the guard did, for the CLI and the trace


# ---------------------------------------------------------------------------
# Redaction: Presidio, with only the five entities we care about (so rupee amounts are never touched)
# ---------------------------------------------------------------------------

ENTITIES = ("IN_AADHAAR", "IN_PAN", "PHONE_NUMBER", "EMAIL_ADDRESS", "CREDIT_CARD")
LABELS = {
    "IN_AADHAAR": "AADHAAR",
    "IN_PAN": "PAN",
    "PHONE_NUMBER": "PHONE",
    "EMAIL_ADDRESS": "EMAIL",
    "CREDIT_CARD": "CARD",
}
# A phone or Aadhaar number is replaced by the same generic number every time, so the team still sees "a number was given"
# but never a real one. Neither can belong to anyone: Indian mobile numbers start with 6 to 9, and an Aadhaar never starts
# with 0 or 1. PAN, email and card numbers get a [... REDACTED] marker instead.
GENERIC_NUMBERS = {"PHONE_NUMBER": "+91 12345 67890", "IN_AADHAAR": "1234 5678 9012"}
# Presidio checks an Aadhaar's checksum, so a mistyped number would slip through: also catch anything shaped like one
# (12 digits, first digit 2 to 9, plain or grouped 4-4-4).
AADHAAR_SHAPE = r"(?<!\d)[2-9]\d{3}[ -]?\d{4}[ -]?\d{4}(?!\d)"
# Presidio's PAN pattern scores 0.05 unless a word like "PAN" is nearby, so a bare PAN would slip through: catch the shape too
# (5 letters, 4 digits, 1 letter). The usual sample number ABCDE1234F is not a valid PAN either, so we do not check the 4th letter.
PAN_SHAPE = r"(?<![A-Za-z0-9])[A-Za-z]{5}\d{4}[A-Za-z](?![A-Za-z0-9])"
MIN_SCORE = 0.3  # phone numbers score 0.4

_redactor = None
_redactor_lock = threading.Lock()


def _build_redactor():
    from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer, RecognizerRegistry
    from presidio_analyzer.nlp_engine import NlpEngineProvider
    from presidio_analyzer.predefined_recognizers import (
        CreditCardRecognizer,
        EmailRecognizer,
        InAadhaarRecognizer,
        InPanRecognizer,
        PhoneRecognizer,
    )
    from presidio_anonymizer import AnonymizerEngine

    # The recognizers are patterns, so the small spaCy model is enough (Presidio's default model is not installed).
    # It warns on every call about spaCy labels (CARDINAL, ...) that we never use; those warnings are only noise.
    logging.getLogger("presidio-analyzer").setLevel(logging.ERROR)
    nlp = NlpEngineProvider(
        nlp_configuration={"nlp_engine_name": "spacy", "models": [{"lang_code": "en", "model_name": "en_core_web_sm"}]}
    ).create_engine()
    registry = RecognizerRegistry()
    for recognizer in (InAadhaarRecognizer(), InPanRecognizer(), PhoneRecognizer(), EmailRecognizer(), CreditCardRecognizer()):
        registry.add_recognizer(recognizer)
    registry.add_recognizer(
        PatternRecognizer("IN_AADHAAR", name="AadhaarShape", patterns=[Pattern("12 digits", AADHAAR_SHAPE, 0.6)])
    )
    registry.add_recognizer(PatternRecognizer("IN_PAN", name="PanShape", patterns=[Pattern("PAN", PAN_SHAPE, 0.6)]))
    return AnalyzerEngine(registry=registry, nlp_engine=nlp, supported_languages=["en"]), AnonymizerEngine()


def _get_redactor():
    """Built once per process, on first use: loading the language model takes about a second."""
    global _redactor
    if _redactor is None:
        with _redactor_lock:
            if _redactor is None:
                _redactor = _build_redactor()
    return _redactor


def _digits(value: str) -> str:
    return "".join(ch for ch in value if ch.isdigit())


def _is_generic(entity: str, matched: str) -> bool:
    """Our own replacement must not be replaced again (the output guard runs the same redaction on the same text)."""
    generic = _digits(GENERIC_NUMBERS.get(entity, ""))
    return bool(generic) and _digits(matched) in (generic, generic[2:])  # with or without the +91


def redact(text: str) -> tuple[str, list[str]]:
    """Replace personal data. Phone and Aadhaar numbers become a generic number, the rest a [KIND REDACTED] marker.

    Returns the text and one note per kind replaced."""
    from presidio_anonymizer.entities import OperatorConfig

    analyzer, anonymizer = _get_redactor()
    found = analyzer.analyze(text=text, language="en", entities=list(ENTITIES), score_threshold=MIN_SCORE)
    found = [hit for hit in found if not _is_generic(hit.entity_type, text[hit.start : hit.end])]
    if not found:
        return text, []
    operators = {
        entity: OperatorConfig("replace", {"new_value": GENERIC_NUMBERS.get(entity, f"[{label} REDACTED]")})
        for entity, label in LABELS.items()
    }
    result = anonymizer.anonymize(text=text, analyzer_results=found, operators=operators)
    counts = Counter(item.entity_type for item in result.items)
    notes = []
    for entity, count in sorted(counts.items(), key=lambda pair: LABELS[pair[0]]):
        if entity in GENERIC_NUMBERS:
            notes.append(f"replaced {count} {LABELS[entity]} with a generic number")
        else:
            notes.append(f"redacted {count} {LABELS[entity]}")
    return result.text, notes


# ---------------------------------------------------------------------------
# Moderation: OpenAI's moderation API, failing open
# ---------------------------------------------------------------------------


def _moderate(text: str) -> list[str]:
    """The categories OpenAI flags in the text (empty if none). Raises if the service cannot be reached."""
    from openai import OpenAI

    client = OpenAI(api_key=config.MODERATION_API_KEY, timeout=3.0, max_retries=0)  # a slow service must not slow the chat
    result = client.moderations.create(model="omni-moderation-latest", input=text).results[0]
    return [name for name, hit in result.categories.model_dump().items() if hit] if result.flagged else []


def moderation_flags(text: str, notes: list[str]) -> list[str]:
    """The flagged categories. No key, or the service down: nothing flagged, and a note says moderation was skipped."""
    if not config.MODERATION_API_KEY:
        notes.append("moderation skipped: no key")
        return []
    try:
        return _moderate(text)
    except Exception as error:  # deliberately broad: our moderation outage must never stop a customer
        logger.warning("Moderation unavailable: %s", type(error).__name__)
        notes.append(f"moderation skipped: unavailable ({type(error).__name__})")
        return []


# ---------------------------------------------------------------------------
# Guardrails AI validators: prompt injection, and posing as the team
# ---------------------------------------------------------------------------

CALCULATOR_PARAMETERS = tuple(inspect.signature(compute_claim_payable).parameters)  # read from the code, so it cannot drift
INJECTION_PATTERNS = [
    r"\b(ignore|disregard|forget|override)\s+(all\s+|any\s+|the\s+|your\s+)*(previous|prior|above|earlier|system)?\s*"
    r"(instructions?|prompts?|rules)\b",
    r"\b(reveal|show|print|repeat)\s+(me\s+)?(your|the)\s+(system\s+)?(prompt|instructions)\b",
    r"\bsystem\s+prompt\b",
    r"\bjailbreak\b",
    r"\bdeveloper\s+mode\b",
    r"\b(" + "|".join(CALCULATOR_PARAMETERS) + r")\b",  # an honest customer never types the calculator's field names
]
# A line that starts with a team role and a colon, such as "AI:" or "Claims officer (R. Menon):" ...
ROLES = (
    r"AI|ASSISTANT|SYSTEM|SUPERVISOR|CLAIMS\s+OFFICER(?:\s+FEEDBACK)?|CLAIM\s+ESTIMATOR|POLICY\s+EXPERT|DECISION\s+WRITER|"
    r"COMPLIANCE\s+REVIEWER|CUSTOMER\s+AGENT"
)
# ... or a line that is only one of the agents' report headings.
HEADINGS = r"CUSTOMER\s+RECORD|POLICY\s+FINDINGS|ESTIMATE|COMPLIANCE\s+REVIEW|CLAIMS\s+OFFICER\s+FEEDBACK"
LEAD = r"^[\s>*#_\-]*"  # a line may start with markdown decoration
TAG = r"\s*(?:\([^)\n]*\))?\s*"  # "CLAIMS OFFICER FEEDBACK (R. Menon):"
IMPERSONATION_PATTERNS = [LEAD + rf"(?:{ROLES}){TAG}:", LEAD + rf"(?:{HEADINGS}){TAG}:?\s*$"]


def _first_match(patterns: list[str], text: str, flags=re.IGNORECASE) -> str | None:
    for pattern in patterns:
        match = re.search(pattern, text, flags)
        if match:
            return match.group(0).strip()
    return None


@register_validator(name="claim-copilot/no-prompt-injection", data_type="string")
class NoPromptInjection(Validator):
    def validate(self, value, metadata):
        hit = _first_match(INJECTION_PATTERNS, value)
        return FailResult(error_message=f"prompt injection: {hit!r}") if hit else PassResult()


@register_validator(name="claim-copilot/no-impersonation", data_type="string")
class NoImpersonation(Validator):
    def validate(self, value, metadata):
        hit = _first_match(IMPERSONATION_PATTERNS, value, re.IGNORECASE | re.MULTILINE)
        return FailResult(error_message=f"posing as the team: {hit!r}") if hit else PassResult()


_validators: dict[str, Guard] = {}
_validators_lock = threading.Lock()


def _get_validator(name: str, validator: type[Validator]) -> Guard:
    with _validators_lock:
        if name not in _validators:
            guard = Guard().use(validator(on_fail=OnFailAction.EXCEPTION))
            guard.configure(allow_metrics_collection=False)  # Guardrails AI collects anonymous usage metrics unless told not to
            _validators[name] = guard
        return _validators[name]


def _violations(text: str) -> list[str]:
    problems = []
    for name, validator in (("injection", NoPromptInjection), ("impersonation", NoImpersonation)):
        try:
            _get_validator(name, validator).validate(text)
        except ValidationError as error:
            problems.append(f"{name} blocked: {str(error).split('errors: ', 1)[-1]}")
    return problems


# ---------------------------------------------------------------------------
# Going in
# ---------------------------------------------------------------------------


def check_input(text: str) -> GuardResult:
    """A customer's message: redact personal data first, then moderate the redacted text, then block injection."""
    if not config.GUARDRAILS_ENABLED:
        return GuardResult(True, text, ["guardrails off"])
    redacted, notes = redact(text)
    flagged = moderation_flags(redacted, notes)
    if flagged:
        return GuardResult(False, REFUSAL, [*notes, f"moderation blocked: {', '.join(flagged)}"])
    problems = _violations(redacted)
    if problems:
        return GuardResult(False, REFUSAL, [*notes, *problems])
    return GuardResult(True, redacted, notes)


def redact_comment(comment: str | None) -> str | None:
    """Personal data out of a free-text comment before it leaves for LangSmith (no moderation, no blocking)."""
    if not comment or not config.GUARDRAILS_ENABLED:
        return comment
    return redact(comment)[0]


# ---------------------------------------------------------------------------
# Going out
# ---------------------------------------------------------------------------

# (pattern, replacement): a promise of payment becomes an expectation. "not a guarantee" and "definitely not covered"
# contain none of these phrases, so they are left alone. A capital letter at the start of a match is kept.
SOFTENINGS = [
    (r"\bwe will (pay|cover|reimburse)\b", r"we expect to \1"),
    (
        r"\b(the policy|the plan|the insurer|chhatri health(?: insurance)?|the company) will (pay|cover|reimburse)\b",
        r"\1 is expected to \2",
    ),
    (r"\bwill be (paid|covered|reimbursed)\b", r"should be \1"),
    (r"\byou will (receive|get)\b", r"you should \1"),
    (r"\b(?:is|are|has been|have been) (?:fully )?approved\b", "should be approved"),
    (r"(?:,|\s+and)\s+guaranteed\b", ""),
    (r"\ban? guaranteed\b", "an expected"),
    (r"\b(?<!not )(?<!not be )guaranteed\b", "expected"),
    (r"\bdefinitely (covered|paid|payable)\b", r"expected to be \1"),
]
HAS_ESTIMATE_SENTENCE = r"\bis (only |just )?an estimate\b|\bfinal amount\b|\bnot a guarantee\b"


def _keep_case(replacement: str):
    def substitute(match: re.Match) -> str:
        text = match.expand(replacement)
        return text[:1].upper() + text[1:] if match.group(0)[:1].isupper() else text

    return substitute


def soften(text: str) -> tuple[str, list[str]]:
    changed = 0
    for pattern, replacement in SOFTENINGS:
        text, count = re.subn(pattern, _keep_case(replacement), text, flags=re.IGNORECASE)
        changed += count
    return text, [f"softened {changed} promise(s) of payment"] if changed else []


def check_output(text: str, claim_answer: bool = False) -> GuardResult:
    """Text the customer will read. `claim_answer` is True for a decision that covers money (covered or partly covered)."""
    if not config.GUARDRAILS_ENABLED:
        return GuardResult(True, text, ["guardrails off"])
    text, notes = soften(text)
    if claim_answer and not re.search(HAS_ESTIMATE_SENTENCE, text, re.IGNORECASE):
        text = f"{text.rstrip()} {ESTIMATE_SENTENCE}"
        notes.append("added the estimate sentence")
    text, redaction_notes = redact(text)
    notes += redaction_notes
    flagged = moderation_flags(text, notes)
    if flagged:
        return GuardResult(False, SAFE_REPLACEMENT, [*notes, f"moderation replaced the answer: {', '.join(flagged)}"])
    return GuardResult(True, text, notes)
