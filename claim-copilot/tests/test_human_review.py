"""The claims officer's sign-off, tested in a one-node graph so `interrupt()` works without a model."""

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from claim_copilot.humans import human_review
from claim_copilot.state import ClaimState

REJECTION = {
    "verdict": "not_covered",
    "payable_amount": 0,
    "cited_clauses": ["SLV-3.2", "SLV-3.4"],
    "answer": "Knee replacement has a 24-month waiting period, and your policy has completed 14 months.",
}


def officer_replies(reply):
    """Run human_review until it pauses, resume it with `reply`, and return the final state."""
    builder = StateGraph(ClaimState)
    builder.add_node("human_review", human_review)
    builder.add_edge(START, "human_review")
    builder.add_edge("human_review", END)
    graph = builder.compile(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "test"}}

    graph.invoke({"messages": [], "decision": REJECTION, "review_issues": [], "revisions": 0}, config)
    paused = graph.get_state(config)
    assert paused.next == ("human_review",)
    assert paused.interrupts[0].value["waiting_for"] == "claims officer"
    return graph.invoke(Command(resume=reply), config)


def test_an_officer_signs_off_with_their_name():
    result = officer_replies("R. Menon")
    assert result["decision"]["signed_off_by"] == "R. Menon"
    assert result["decision"]["verdict"] == "not_covered"


def test_an_officer_can_rewrite_the_customer_message():
    result = officer_replies({"officer": "R. Menon", "answer": "We are sorry: this claim is not payable yet."})
    assert result["decision"]["answer"] == "We are sorry: this claim is not payable yet."
    assert result["decision"]["signed_off_by"] == "R. Menon"
