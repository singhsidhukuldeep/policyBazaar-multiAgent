"""The two places a person steps in: the customer, and a claims officer.

`interrupt(payload)` pauses the graph and hands the payload to the outside world. The checkpointer
keeps the paused state, so the wait can last a second or a week. The caller resumes with
`Command(resume=reply)`, and `reply` becomes the return value of `interrupt(...)`.
"""

from typing import Any, Literal

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph import END
from langgraph.types import Command, interrupt
from pydantic import BaseModel, ConfigDict, Field, model_validator

from claim_copilot.state import ClaimState


def ask_customer(state: ClaimState):
    """The writer's answer is a question. Pause until the customer replies, then add the reply to the conversation."""
    reply = interrupt({"waiting_for": "customer", "question": state["decision"]["answer"]})
    return {"messages": [HumanMessage(str(reply))]}


class OfficerReply(BaseModel):
    """What a claims officer may answer. Anything else is refused, so a "no" can never pass as a sign-off."""

    model_config = ConfigDict(extra="forbid")

    action: Literal["approve", "edit", "send_back"]
    officer: str = Field(min_length=1, description="The officer's name; it is recorded on the decision.")
    answer: str | None = Field(default=None, description="edit: the new message for the customer.")
    feedback: str | None = Field(default=None, description="send_back: what the team must re-check, and why.")

    @model_validator(mode="after")
    def _action_needs_its_text(self):
        if not self.officer.strip():
            raise ValueError("officer must be a name")
        for action, field in (("edit", "answer"), ("send_back", "feedback")):
            text = getattr(self, field)
            if self.action == action and not (text and text.strip()):
                raise ValueError(f"action '{action}' needs '{field}'")
            if self.action != action and text is not None:
                raise ValueError(f"'{field}' belongs to action '{action}' only")
        return self


def parse_officer_reply(reply: Any) -> OfficerReply:
    """Check a reply before it is used. Raises ValueError (pydantic's ValidationError is one) if it is not valid."""
    if isinstance(reply, OfficerReply):
        return reply
    if not isinstance(reply, dict):
        raise ValueError(
            'A claims officer replies with an object such as {"action": "approve", "officer": "R. Menon"}; '
            '"action" is approve, edit (with "answer") or send_back (with "feedback").'
        )
    return OfficerReply.model_validate(reply)


def human_review(state: ClaimState) -> Command[Literal["claim_estimator", "__end__"]]:
    """A claims officer approves, edits, or sends the draft back to the team with feedback."""
    if state.get("officer_feedback"):
        reason = "The team re-checked the claim after your feedback. This is the revised draft."
    elif state["review_issues"]:
        reason = "The compliance reviewer still has open issues after the allowed rewrites."
    else:
        reason = "The decision is a rejection, and every rejection needs a claims officer's sign-off."
    # The graph stops here. On resume, this node runs again from the top and interrupt() returns the officer's reply.
    raw = interrupt(
        {"waiting_for": "claims officer", "reason": reason, "decision": state["decision"], "open_issues": state["review_issues"]}
    )
    reply = parse_officer_reply(raw)

    if reply.action == "send_back":
        # Why the estimator, not the supervisor's judgement: the officer's facts change the amount, and the amount
        # may only come from the calculator. The old estimate is cleared so it can never be reused by mistake.
        note = f"CLAIMS OFFICER FEEDBACK ({reply.officer}): {reply.feedback}"
        update = {
            "messages": [AIMessage(note, name="human_review")],
            "officer_feedback": reply.feedback,
            "estimate": None,
            "review_issues": [],
            "revisions": 0,
        }
        return Command(goto="claim_estimator", update=update)

    decision = dict(state["decision"])
    if reply.action == "edit":  # only the customer's message changes; the verdict and amount stay the calculator's
        decision["answer"] = reply.answer
    decision["signed_off_by"] = reply.officer
    decision["note_to_officer"] = ""  # private to the officer: a released decision never carries it
    note = f"Signed off by {reply.officer}.\n\n{decision['answer']}"
    update = {
        "decision": decision,
        "officer_feedback": None,
        "review_issues": [],
        "revisions": 0,
        "messages": [AIMessage(note, name="human_review")],
    }
    return Command(goto=END, update=update)
