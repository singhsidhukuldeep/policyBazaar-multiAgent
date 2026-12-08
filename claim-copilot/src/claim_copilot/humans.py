"""The two places a person steps in: the customer, and a claims officer.

`interrupt(payload)` pauses the graph and hands the payload to the outside world. The checkpointer
keeps the paused state, so the wait can last a second or a week. The caller resumes with
`Command(resume=reply)`, and `reply` becomes the return value of `interrupt(...)`.
"""

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.types import interrupt

from claim_copilot.state import ClaimState


def ask_customer(state: ClaimState):
    """The writer's answer is a question. Pause until the customer replies, then add the reply to the conversation."""
    reply = interrupt({"waiting_for": "customer", "question": state["decision"]["answer"]})
    return {"messages": [HumanMessage(str(reply))]}


def human_review(state: ClaimState):
    """Request a claims officer's sign-off on a rejection, or on a draft compliance could not clear."""
    reason = (
        "The compliance reviewer still has open issues after the allowed rewrites."
        if state["review_issues"]
        else "The decision is a rejection, and every rejection needs a claims officer's sign-off."
    )
    # The graph stops here. On resume, this node runs again from the top and interrupt() returns the officer's reply.
    reply = interrupt(
        {"waiting_for": "claims officer", "reason": reason, "decision": state["decision"], "open_issues": state["review_issues"]}
    )
    if isinstance(reply, str):  # a bare name is enough to approve
        reply = {"officer": reply}

    decision = dict(state["decision"])
    if reply.get("answer"):  # the officer may rewrite the customer message
        decision["answer"] = reply["answer"]
    decision["signed_off_by"] = reply.get("officer", "unnamed officer")
    note = f"Signed off by {decision['signed_off_by']}.\n\n{decision['answer']}"
    return {"decision": decision, "review_issues": [], "revisions": 0, "messages": [AIMessage(note, name="human_review")]}
