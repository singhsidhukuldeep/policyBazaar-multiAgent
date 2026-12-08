"""The two places a person steps in: the customer, and a claims officer.

`interrupt(payload)` pauses the graph and hands the payload to the outside world. The checkpointer
keeps the paused state, so the wait can last a second or a week. The caller resumes with
`Command(resume=reply)`, and `reply` becomes the return value of `interrupt(...)`.
"""

from typing import Literal

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph import END
from langgraph.types import Command, interrupt
from pydantic import BaseModel, ConfigDict, Field, model_validator

from claim_copilot.state import ClaimState
from claim_copilot.transcript import CLAIMS_OFFICER


def ask_customer(state: ClaimState):
    """The writer's answer is a question. Pause until the customer replies, then add the reply to the conversation."""
    reply = interrupt({"waiting_for": "customer", "question": state["decision"]["answer"]})
    return {"messages": [HumanMessage(str(reply))]}


class OfficerReply(BaseModel):
    """What a claims officer sends back when the copilot pauses for their review.

    approve    send the draft to the customer as it is
    edit       send it with `answer` as the new customer message
    send_back  return it to the team with `feedback`: a correction, a new fact, or a question

    Strict on purpose: unknown keys, and text that does not belong to the action (feedback on an
    approval, for example), are refused. An objection must never be read as an approval.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    action: Literal["approve", "edit", "send_back"]
    officer: str = Field(min_length=1, description="The officer's name, recorded on the decision.")
    answer: str | None = Field(default=None, description="The new customer message. Only for edit, and required there.")
    feedback: str | None = Field(default=None, description="What the team must address. Only for send_back, and required there.")

    @model_validator(mode="after")
    def _fields_match_the_action(self):
        needs = {"approve": None, "edit": "answer", "send_back": "feedback"}[self.action]
        for name in ("answer", "feedback"):
            given = bool(getattr(self, name))
            if name == needs and not given:
                raise ValueError(f"{self.action} needs '{name}'")
            if name != needs and getattr(self, name) is not None:
                raise ValueError(f"{self.action} does not take '{name}'; choose the action that matches what you wrote")
        return self


def open_send_backs(notes: list[dict]) -> list[dict]:
    """The send-backs on the draft under review: those since the last sign-off on this thread."""
    since_last_sign_off = []
    for note in notes:
        if note["action"] in ("approve", "edit"):
            since_last_sign_off = []
        elif note["action"] == "send_back":
            since_last_sign_off.append(note)
    return since_last_sign_off


def review_reason(state: ClaimState) -> str:
    """Why this draft is waiting for a claims officer."""
    if state.get("officer_sent_back"):
        return "You sent the previous draft back. This is the team's revision."
    if state["review_issues"]:
        return "The compliance reviewer still has open issues after the allowed rewrites."
    return "The decision is a rejection, and every rejection needs a claims officer's sign-off."


def human_review(state: ClaimState) -> Command[Literal["supervisor", "__end__"]]:
    """A claims officer approves the draft, edits it, or sends it back to the team with feedback."""
    # The graph stops here. On resume, this node runs again from the top and interrupt() returns the officer's reply.
    raw_reply = interrupt(
        {
            "waiting_for": "claims officer",
            "reason": review_reason(state),
            "decision": state["decision"],
            "open_issues": state["review_issues"],
            "send_backs": open_send_backs(state.get("officer_notes", [])),
        }
    )
    reply = OfficerReply.model_validate(raw_reply)  # anything unclear is refused here; the graph stays paused

    if reply.action == "send_back":
        note = f"CLAIMS OFFICER {reply.officer} sent the draft back. Feedback: {reply.feedback}"
        return Command(
            goto="supervisor",  # the supervisor decides whether a specialist must check something again
            update={
                "messages": [AIMessage(note, name=CLAIMS_OFFICER)],  # the sender label is what gives it authority
                "officer_notes": [{"officer": reply.officer, "action": "send_back", "feedback": reply.feedback}],
                "officer_sent_back": True,
                "review_issues": [],
                "revisions": 0,  # the writer gets a fresh set of rewrites for the revision
            },
        )

    decision = dict(state["decision"])
    if reply.action == "edit":
        decision["answer"] = reply.answer
    decision["signed_off_by"] = reply.officer
    note = f"Signed off by {reply.officer} ({reply.action}).\n\n{decision['answer']}"
    return Command(
        goto=END,
        update={
            "decision": decision,
            "messages": [AIMessage(note, name="human_review")],
            "officer_notes": [{"officer": reply.officer, "action": reply.action}],
            "officer_sent_back": False,
            "review_issues": [],
            "revisions": 0,
        },
    )
