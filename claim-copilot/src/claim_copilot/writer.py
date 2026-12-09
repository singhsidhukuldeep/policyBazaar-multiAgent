"""The decision writer: turns the team conversation into the team's structured answer.

A verdict and an amount can be checked automatically against a known right answer,
which free text cannot. That is why the decision is structured.
"""

from typing import Literal

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, get_buffer_string
from pydantic import BaseModel, Field

from claim_copilot.config import get_llm
from claim_copilot.state import ClaimState

WRITER_PROMPT = """You write the claims team's reply to the customer's latest question, using only what is in the team's conversation. Your colleagues have already done the research and the calculation; your job is to state the outcome accurately and explain it clearly.

verdict:
- covered: the claim is payable in full.
- partially_covered: the claim is payable, but for less than the billed amount.
- not_covered: nothing is payable, for example because a waiting period has not been completed or an exclusion applies.
- info_only: the customer asked what the policy says, or whether a condition such as a waiting period has been met, not about a specific claim. Use it even when part of the answer is uncertain, and explain the uncertainty in the answer.
- need_more_info: the customer asked about a claim but left out the treatment or the bill amount, so no estimate could be calculated. The answer is then a short question asking them for exactly that. Never use it once the estimator has given a result. Details such as the room type, or whether an accident was involved, are covered by the estimator's stated assumptions: answer on those assumptions, and mention the one that matters.
- cannot_answer: the question is outside health insurance cover, the customer's record cannot be found, or the supervisor says the team is running out of steps and the claim estimator has not reported. In that last case, say that the estimate could not be completed.

payable_amount: copy the calculator's payable amount exactly, and never work one out yourself. Use 0 when nothing is payable or when there is no claim amount to give.

cited_clauses: the clause IDs your answer actually uses, usually two to five. Cite only IDs that appear in the conversation, and leave out clauses that were looked up but did not affect the outcome.

answer: write to the customer directly, in plain language, in under 120 words. When money is deducted, explain each deduction with its rupee figure and its clause ID. When the verdict is covered, partially_covered or not_covered, close by making clear that this is an estimate and that the final amount depends on the insurer's assessment of the actual bills and documents. Other verdicts do not need that sentence.

If the compliance reviewer sent your previous draft back, fix exactly what it objected to.

CLAIMS OFFICER FEEDBACK: if the conversation holds a message under this heading, a claims officer sent your earlier draft back, and the estimator has re-checked the claim with the officer's facts. Answer the customer's original question again, using the new ESTIMATE and treating the officer's facts as true. Also fill note_to_officer: a short note to that officer saying what changed because of their feedback and why. Otherwise leave note_to_officer empty."""

Verdict = Literal["covered", "partially_covered", "not_covered", "info_only", "need_more_info", "cannot_answer"]
CLAIM_VERDICTS = ("covered", "partially_covered", "not_covered")  # the verdicts that decide a claim


class ClaimDecision(BaseModel):
    verdict: Verdict
    payable_amount: int = Field(
        description="Rupees the insurer is expected to pay. 0 if nothing is payable or there is no amount to give."
    )
    cited_clauses: list[str] = Field(description="Clause IDs the answer relies on, for example SLV-4.1.")
    answer: str = Field(description="The reply to the customer.")
    note_to_officer: str = Field(
        default="",
        description="Only when a claims officer sent the draft back: what changed because of their feedback. Never shown to the customer.",
    )


def _writer_llm():
    return get_llm().with_structured_output(ClaimDecision)


def decision_writer(state: ClaimState):
    written = _writer_llm().invoke([SystemMessage(WRITER_PROMPT), HumanMessage(get_buffer_string(state["messages"]))])
    decision = written.model_dump()
    if not state.get("officer_feedback"):  # a rule that can be written down: the note exists only after a send-back
        decision["note_to_officer"] = ""
    return {"decision": decision, "messages": [AIMessage(decision["answer"], name="decision_writer")]}
