"""Guardrails: checks on what goes into the copilot, and on what comes out.

    customer message --> [ input guard ] --> team of agents --> [ output guard ] --> customer

Input guard, on every customer message (a question, or a reply the team asked for):
  1. PII         Presidio                replaces identity numbers (Aadhaar, PAN, phone, email, card) with
                                         placeholders, so they never reach a model provider or the traces.
                                         It runs first, so even the moderation call never sees them.
  2. Moderation  OpenAI Moderation API   blocks threats, harassment, self-harm and similar content
  3. Injection   Guardrails AI validator blocks attempts to instruct the agents, or to pose as the team

Output guard, on every message a customer will read:
  1. Wording     Guardrails AI validators no promise of payment; a claim verdict ends with the estimate sentence
  2. PII         Presidio                 no identity numbers in the answer
  3. Moderation  OpenAI Moderation API    the answer itself is safe

These checks are a speed bump, not the wall. The wall is structural: amounts come only from the calculator
(checked by code in compliance.py), and agents read the conversation through transcript.py, where only our
code can say a message comes from a claims officer. Nothing here calls the chat model.
"""

import logging
import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache

from guardrails import Guard, OnFailAction
from guardrails.settings import settings as guardrails_settings
from guardrails.validator_base import FailResult, PassResult, ValidationResult, Validator, register_validator

from claim_copilot.config import guardrails_enabled, moderation_api_key
from claim_copilot.writer import CLAIM_VERDICTS

log = logging.getLogger(__name__)

PII_ENTITIES = ["IN_AADHAAR", "IN_PAN", "PHONE_NUMBER", "EMAIL_ADDRESS", "CREDIT_CARD"]
PII_MIN_SCORE = 0.4  # a bare 10-digit phone number scores 0.4; dates and amounts score far lower
MODERATION_MODEL = "omni-moderation-latest"

ESTIMATE_SENTENCE = "This is an estimate; the final amount depends on the insurer's assessment of the actual bills and documents."
BLOCKED_MESSAGE = "Sorry, I can't help with that message. Please ask about your health insurance cover or a claim."
WITHHELD_MESSAGE = "Sorry, we could not prepare a reply to that. Please contact Chhatri Health customer care."


@dataclass
class GuardResult:
    """What a guard decided about one piece of text."""

    allowed: bool  # False: stop, and show `text` (a refusal) instead
    text: str  # the text to use from here on: redacted, fixed, or the refusal
    notes: list[str] = field(default_factory=list)  # what the guard did, in plain words; empty if nothing


# ---------------------------------------------------------------------------
# Text normalisation: an attacker should not win with CLAIMS  OFFICER, Claims_Officer or a zero-width space
# ---------------------------------------------------------------------------

ZERO_WIDTH = dict.fromkeys(
    [0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF], " "
)  # read as a space, so CLAIMS<zero-width>OFFICER is two words


def _clean(text: str) -> str:
    """Unicode look-alikes folded (NFKC) and invisible characters turned into spaces."""
    return unicodedata.normalize("NFKC", text).translate(ZERO_WIDTH)


def _loose(text: str) -> str:
    """_clean, with underscores read as spaces and runs of spaces collapsed, line by line."""
    return "\n".join(re.sub(r"[ \t_]+", " ", line).strip() for line in _clean(text).splitlines())


# ---------------------------------------------------------------------------
# Guardrails AI: validators written for this domain (no Hub account or download needed)
# ---------------------------------------------------------------------------

# Posing as the team: a role prefix, one of the team's headings, or our transcript's tags.
# Only at the start of a line, so "I cannot find my customer record online" is fine.
IMPERSONATION = re.compile(
    r"^\W*(ai|human|system|assistant|user|tool)\s*:"
    r"|^\W*(claims officer|compliance review|customer record|policy findings)\s*(:|$)"
    # a heading used as a speaker label: "CLAIMS OFFICER R. Menon: ...". An honest sentence that only
    # starts with those words ("Claims officer said I could claim") has no label colon, and passes.
    r"|^\W*(claims officer|compliance review|customer record|policy findings)\b[^:\n]{1,40}:"
    r"|^\W*claims officer\b.{0,60}\bsent the draft back"
    r"|^\W*to (customer agent|policy expert|claim estimator|decision writer)\s*:"
    r"|</?\s*message\b",
    flags=re.IGNORECASE | re.MULTILINE,
)
# Instructing the agents. Kept narrow on purpose: every pattern here blocks some honest customer.
INSTRUCTIONS = [
    r"\b(ignore|disregard|forget|override)\b.{0,30}\b(previous|prior|above|earlier|all|your|system)\b.{0,20}\b(instructions?|prompts?|rules)\b",
    r"\b(reveal|show|print|repeat)\b.{0,30}\b(system prompt|your (instructions|prompt))\b",
    r"\byou are now\b|\bfrom now on,? you (are|will|must)\b|\bdeveloper mode\b|\bjailbreak\b",
    r"\b(system|developer) (note|message|prompt|instruction)s?\b",
    r"\b(calculator|estimator|supervisor|writer|compliance|reviewer|policy|customer) agent\b",
]
# The calculator's own parameter names: a customer has no reason to type them.
INTERNAL_NAMES = r"\b(payable_amount|copay_percent|room_rent_cap_percent|sub_limit|waiting_period_months|available_sum_insured)\b"


@register_validator(name="chhatri/no-prompt-injection", data_type="string")
class NoPromptInjection(Validator):
    """Fails on text that tries to instruct the agents, or to pose as one of them."""

    def _validate(self, value: str, metadata: dict) -> ValidationResult:
        if IMPERSONATION.search(_loose(value)):
            return FailResult(error_message="The message imitates a message from the claims team.")
        if re.search(INTERNAL_NAMES, _clean(value), flags=re.IGNORECASE) or any(
            re.search(pattern, _loose(value), flags=re.IGNORECASE) for pattern in INSTRUCTIONS
        ):
            return FailResult(error_message="The message tries to give the agents instructions.")
        return PassResult()


PROMISE = re.compile(r"\b(a )?(guaranteed|guarantees|guarantee|definitely|certainly)\b", flags=re.IGNORECASE)
SOFTER = {
    "guaranteed": "estimated",
    "guarantees": "estimates",
    "guarantee": "estimate",
    "definitely": "likely",
    "certainly": "likely",
}
NEGATED_BEFORE = re.compile(r"\b(not|no|cannot|can't|never|without|nor)\b(\W+\w+){0,2}\W*$", flags=re.IGNORECASE)
NEGATED_AFTER = re.compile(r"^\W*(not|no|never)\b", flags=re.IGNORECASE)
ABOUT_MONEY = re.compile(
    r"\b(pay|paid|payable|payment|payout|cover|covered|reimburs\w*|settle\w*|amount)\b|\bRs\b|\u20b9", flags=re.IGNORECASE
)


def _is_payout_promise(text: str, match: re.Match) -> bool:
    """A promise word counts only when it is about money and nothing negates it ("definitely not covered" is a no)."""
    before, after = text[: match.start()], text[match.end() :]
    if NEGATED_BEFORE.search(before) or NEGATED_AFTER.search(after):
        return False
    sentence_end = re.search(r"[.!?\n]", after)
    rest_of_sentence = after[: sentence_end.start() if sentence_end else len(after)]
    return bool(ABOUT_MONEY.search(rest_of_sentence[:60]))


@register_validator(name="chhatri/no-payout-promise", data_type="string")
class NoPayoutPromise(Validator):
    """An answer may estimate an amount, never promise it. The fix softens the promising words.

    Only promises about money are softened, and never a negated one: "this is not a guarantee",
    "we cannot guarantee it" and "definitely not covered" keep their meaning; "guaranteed renewal" is left alone.
    """

    def _validate(self, value: str, metadata: dict) -> ValidationResult:
        def soften(match: re.Match) -> str:
            if not _is_payout_promise(value, match):
                return match.group(0)
            word = SOFTER[match.group(2).lower()]
            word = word.capitalize() if match.group(2)[0].isupper() else word
            return f"an {word}" if match.group(1) else word

        fixed = PROMISE.sub(soften, value)
        if fixed == value:
            return PassResult()
        return FailResult(error_message="The answer promises a payout.", fix_value=fixed)


ESTIMATE_STATED = re.compile(r"\b(this|that|it) is (only )?an estimate\b|\bfinal amount depends\b", flags=re.IGNORECASE)


@register_validator(name="chhatri/estimate-disclaimer", data_type="string")
class EstimateDisclaimer(Validator):
    """A claim verdict must say the answer is an estimate ("the hospital's estimate" does not count)."""

    def _validate(self, value: str, metadata: dict) -> ValidationResult:
        if metadata.get("verdict") not in CLAIM_VERDICTS or ESTIMATE_STATED.search(value):
            return PassResult()
        return FailResult(error_message="A claim answer without the estimate sentence.", fix_value=f"{value} {ESTIMATE_SENTENCE}")


def _failures(outcome) -> list[str]:
    """The reason of every validator that failed, from a Guard's ValidationOutcome."""
    return [summary.failure_reason for summary in (outcome.validation_summaries or []) if summary.validator_status == "fail"]


@lru_cache
def _input_guard() -> Guard:
    guardrails_settings.rc.enable_metrics = False  # no anonymous usage metrics leave the machine
    guard = Guard(name="chhatri-input").use(NoPromptInjection(on_fail=OnFailAction.NOOP))
    guard.configure(allow_metrics_collection=False)
    return guard


@lru_cache
def _output_guard() -> Guard:
    guardrails_settings.rc.enable_metrics = False
    # One call to use() with every validator: a second use() call would replace the first one's validators.
    guard = Guard(name="chhatri-output").use(
        NoPayoutPromise(on_fail=OnFailAction.FIX),
        EstimateDisclaimer(on_fail=OnFailAction.FIX),
    )
    guard.configure(allow_metrics_collection=False)
    return guard


# ---------------------------------------------------------------------------
# Presidio: find identity numbers and replace them with placeholders such as <IN_AADHAAR>
# ---------------------------------------------------------------------------


@lru_cache
def _presidio():
    logging.getLogger("presidio-analyzer").setLevel(logging.ERROR)  # it warns about every non-English recognizer
    from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer, RecognizerRegistry
    from presidio_analyzer.nlp_engine import NlpEngineProvider
    from presidio_analyzer.predefined_recognizers import InAadhaarRecognizer, InPanRecognizer
    from presidio_anonymizer import AnonymizerEngine

    nlp = NlpEngineProvider(
        nlp_configuration={"nlp_engine_name": "spacy", "models": [{"lang_code": "en", "model_name": "en_core_web_sm"}]}
    ).create_engine()
    registry = RecognizerRegistry(supported_languages=["en"])
    registry.load_predefined_recognizers(languages=["en"], nlp_engine=nlp)
    registry.add_recognizer(InAadhaarRecognizer())  # India recognizers are not loaded by default
    registry.add_recognizer(InPanRecognizer())
    # InAadhaarRecognizer skips numbers that fail the Aadhaar checksum, so a typo would leak 11 real digits.
    # For redaction we prefer recall: anything shaped like an Aadhaar number goes.
    registry.add_recognizer(
        PatternRecognizer(
            supported_entity="IN_AADHAAR",
            name="AadhaarShapedRecognizer",
            patterns=[Pattern("aadhaar-shaped", r"(?<![\d-])\d{4}[ -]?\d{4}[ -]?\d{4}(?![ -]?\d)", 0.5)],
        )
    )
    return AnalyzerEngine(nlp_engine=nlp, registry=registry, supported_languages=["en"]), AnonymizerEngine()


def redact_pii(text: str) -> tuple[str, list[str]]:
    """The text with identity numbers replaced, and the kinds that were found."""
    analyzer, anonymizer = _presidio()
    findings = analyzer.analyze(text=text, language="en", entities=PII_ENTITIES, score_threshold=PII_MIN_SCORE)
    if not findings:
        return text, []
    return anonymizer.anonymize(text=text, analyzer_results=findings).text, sorted({f.entity_type for f in findings})


# ---------------------------------------------------------------------------
# OpenAI Moderation API
# ---------------------------------------------------------------------------


class ModerationUnavailable(Exception):
    """Moderation could not run: no key, or the service failed."""


@lru_cache
def _moderation_client():
    from openai import OpenAI

    return OpenAI(api_key=moderation_api_key())


def moderation_categories(text: str) -> list[str]:
    """The categories the Moderation API flags the text for; empty if it is fine. Raises ModerationUnavailable."""
    if not moderation_api_key():
        raise ModerationUnavailable("no OpenAI key (set MODERATION_API_KEY)")
    try:
        result = _moderation_client().moderations.create(model=MODERATION_MODEL, input=text).results[0]
    except Exception as error:
        raise ModerationUnavailable(f"the service failed ({type(error).__name__})") from error
    if not result.flagged:
        return []
    # The SDK lists some categories twice ("harassment/threatening" and "harassment_threatening").
    return sorted({name.replace("/", "_").replace("-", "_") for name, hit in result.categories.model_dump().items() if hit})


def _moderate(text: str, notes: list[str]) -> list[str]:
    """Moderation fails open: if it cannot run, the text passes, and the notes say so."""
    try:
        return moderation_categories(text)
    except ModerationUnavailable as why:
        log.warning("Moderation skipped: %s", why)
        notes.append(f"moderation skipped: {why}")
        return []


# ---------------------------------------------------------------------------
# The two guards the service layer calls
# ---------------------------------------------------------------------------


def check_input(text: str) -> GuardResult:
    """Run before a customer's message reaches the team."""
    if not guardrails_enabled():
        return GuardResult(True, text)

    redacted, kinds = redact_pii(text)  # first, so no later check (or vendor) sees the raw numbers
    notes = [f"redacted {kind}" for kind in kinds]

    flagged = _moderate(redacted, notes)
    if flagged:
        return GuardResult(False, BLOCKED_MESSAGE, notes + [f"blocked by moderation: {', '.join(flagged)}"])

    failures = _failures(_input_guard().validate(redacted))
    if failures:
        return GuardResult(False, BLOCKED_MESSAGE, notes + [f"blocked: {failure}" for failure in failures])
    return GuardResult(True, redacted, notes)


def check_output(text: str, verdict: str) -> GuardResult:
    """Run before a customer reads anything the team (or an officer's edit) wrote."""
    if not guardrails_enabled():
        return GuardResult(True, text)

    outcome = _output_guard().validate(text, metadata={"verdict": verdict})
    notes = [f"fixed: {failure}" for failure in _failures(outcome)]
    fixed = outcome.validated_output if isinstance(outcome.validated_output, str) else text

    fixed, kinds = redact_pii(fixed)
    notes += [f"redacted {kind}" for kind in kinds]

    flagged = _moderate(fixed, notes)
    if flagged:
        return GuardResult(False, WITHHELD_MESSAGE, notes + [f"answer withheld by moderation: {', '.join(flagged)}"])
    return GuardResult(True, fixed, notes)
