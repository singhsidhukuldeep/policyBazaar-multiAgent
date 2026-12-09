"""The claims officer's reply, tested in a small graph so `interrupt()` works without a model."""

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from claim_copilot.app import Copilot
from claim_copilot.humans import human_review, parse_officer_reply
from claim_copilot.state import ClaimState

REJECTION = {
    "verdict": "not_covered",
    "payable_amount": 0,
    "cited_clauses": ["SLV-3.2", "SLV-3.4"],
    "answer": "Knee replacement has a 24-month waiting period, and your policy has completed 14 months.",
}
ESTIMATE = {"eligible": False, "payable_amount": 0, "customer_pays": 400000, "steps": []}
FEEDBACK = "The knee was injured in a road accident last week. Re-check the waiting period."


def estimator_stub(state: ClaimState):
    """Stands in for the real estimator, so the test can see that a send-back reaches it."""
    return {"messages": [("ai", "ESTIMATE (stub)")]}


def paused_graph():
    """human_review, plus a stub for the node a send-back goes to. Returns the graph, its config, and the paused state."""
    builder = StateGraph(ClaimState)
    builder.add_node("human_review", human_review)
    builder.add_node("claim_estimator", estimator_stub)
    builder.add_edge(START, "human_review")
    builder.add_edge("claim_estimator", END)
    graph = builder.compile(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "test"}}

    start = {"messages": [], "decision": REJECTION, "estimate": ESTIMATE, "review_issues": [], "revisions": 0}
    graph.invoke(start, config)
    paused = graph.get_state(config)
    assert paused.next == ("human_review",)
    assert paused.interrupts[0].value["waiting_for"] == "claims officer"
    return graph, config


def officer_replies(reply):
    """Run human_review until it pauses, resume it with `reply`, and return the final state."""
    graph, config = paused_graph()
    return graph.invoke(Command(resume=reply), config)


# --- approve and edit end the run, signed by the officer --------------------------------------------------------------


def test_an_officer_signs_off_with_their_name():  # changed on purpose: a bare name no longer means approval
    result = officer_replies({"action": "approve", "officer": "R. Menon"})
    assert result["decision"]["signed_off_by"] == "R. Menon"
    assert result["decision"]["verdict"] == "not_covered"


def test_an_officer_can_rewrite_the_customer_message():  # changed on purpose: the reply names its action
    result = officer_replies({"action": "edit", "officer": "R. Menon", "answer": "We are sorry: this claim is not payable yet."})
    assert result["decision"]["answer"] == "We are sorry: this claim is not payable yet."
    assert result["decision"]["signed_off_by"] == "R. Menon"


def test_an_edit_changes_only_the_message():
    result = officer_replies({"action": "edit", "officer": "R. Menon", "answer": "New text."})
    assert result["decision"]["verdict"] == "not_covered" and result["decision"]["payable_amount"] == 0


# --- send_back returns the draft to the team, and signs nothing -------------------------------------------------------


def test_a_send_back_goes_to_the_estimator_with_the_feedback_and_signs_nothing():
    result = officer_replies({"action": "send_back", "officer": "R. Menon", "feedback": FEEDBACK})
    assert "signed_off_by" not in result["decision"]
    assert result["officer_feedback"] == FEEDBACK
    assert result["estimate"] is None  # the old calculator result must not survive
    texts = [(m.name, m.text) for m in result["messages"]]
    assert ("human_review", f"CLAIMS OFFICER FEEDBACK (R. Menon): {FEEDBACK}") in texts
    assert result["messages"][-1].text == "ESTIMATE (stub)"  # the estimator ran after the feedback


def test_approving_clears_a_pending_send_back():
    graph, config = paused_graph()
    graph.update_state(config, {"officer_feedback": FEEDBACK})
    result = graph.invoke(Command(resume={"action": "approve", "officer": "R. Menon"}), config)
    assert result["officer_feedback"] is None


# --- a reply that is not valid is refused, never treated as a sign-off ------------------------------------------------

INVALID_REPLIES = [
    "R. Menon",  # a bare name used to approve
    "NO, do not send this. It was a road accident, recheck the waiting period.",
    {"officer": "R. Menon", "approved": False, "comment": "recheck"},  # no action, unknown keys
    {"action": "reject", "officer": "R. Menon"},
    {"action": "approve", "officer": ""},
    {"action": "approve", "officer": "R. Menon", "approved": False},
    {"action": "edit", "officer": "R. Menon"},  # edit needs the new answer
    {"action": "send_back", "officer": "R. Menon"},  # send_back needs feedback
    {"action": "send_back", "officer": "R. Menon", "feedback": "  "},
    {"action": "approve", "officer": "R. Menon", "feedback": "x"},  # feedback belongs to send_back
]


@pytest.mark.parametrize("reply", INVALID_REPLIES)
def test_an_invalid_reply_is_refused(reply):
    with pytest.raises(ValueError):
        parse_officer_reply(reply)


def test_an_invalid_reply_leaves_the_conversation_waiting_for_the_officer():
    copilot = Copilot()
    graph, config = paused_graph()
    copilot.graph = graph  # the service layer, over the small graph
    with pytest.raises(ValueError):
        copilot.reply_as_officer("test", "NO, do not send this.")
    assert copilot.current_turn("test").status == "waiting_for_officer"
    assert "signed_off_by" not in copilot.current_turn("test").decision


def test_a_released_decision_never_carries_the_note_to_the_officer():
    for reply in (
        {"action": "approve", "officer": "R. Menon"},
        {"action": "edit", "officer": "R. Menon", "answer": "New text."},
    ):
        graph, config = paused_graph()
        graph.update_state(config, {"decision": {**REJECTION, "note_to_officer": "Waiting period waived."}})
        result = graph.invoke(Command(resume=reply), config)
        assert result["decision"]["note_to_officer"] == "", reply["action"]
