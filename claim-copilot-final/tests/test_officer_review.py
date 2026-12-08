"""The claims officer's review, tested in a small graph so `interrupt()` works without a model.

The real supervisor is replaced by a stand-in node that only records that the draft came back to the team.
"""

import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command
from pydantic import ValidationError

from claim_copilot.app import Copilot, officer_reply
from claim_copilot.graph import MAX_REVISIONS
from claim_copilot.humans import OfficerReply, human_review
from claim_copilot.state import ClaimState

REJECTION = {
    "verdict": "not_covered",
    "payable_amount": 0,
    "cited_clauses": ["SLV-3.2", "SLV-3.4"],
    "answer": "Knee replacement has a 24-month waiting period, and your policy has completed 14 months.",
    "note_to_officer": "",
}
TEAM_TOOK_IT_BACK = "stand-in supervisor: the draft is back with the team"


def build_review_graph():
    builder = StateGraph(ClaimState)
    builder.add_node("human_review", human_review)
    builder.add_node("supervisor", lambda state: {"messages": [AIMessage(TEAM_TOOK_IT_BACK, name="supervisor")]})
    builder.add_edge(START, "human_review")
    builder.add_edge("supervisor", END)
    return builder.compile(checkpointer=InMemorySaver())


def pause_for_officer(graph, config, **state):
    graph.invoke({"messages": [], "decision": REJECTION, "review_issues": [], "revisions": 0, **state}, config)
    paused = graph.get_state(config)
    assert paused.next == ("human_review",)
    assert paused.interrupts[0].value["waiting_for"] == "claims officer"
    return paused


def officer_replies(reply, **state):
    graph, config = build_review_graph(), {"configurable": {"thread_id": "test"}}
    pause_for_officer(graph, config, **state)
    return graph.invoke(Command(resume=reply), config)


# --------------------------------------------------------------------- approve and edit


def test_approve_signs_off_and_finishes():
    result = officer_replies({"action": "approve", "officer": "R. Menon"})
    assert result["decision"]["signed_off_by"] == "R. Menon"
    assert result["decision"]["answer"] == REJECTION["answer"]
    assert result["officer_sent_back"] is False
    assert result["officer_notes"] == [{"officer": "R. Menon", "action": "approve"}]
    assert TEAM_TOOK_IT_BACK not in [m.content for m in result["messages"]]


def test_edit_replaces_the_answer_and_signs_off():
    result = officer_replies({"action": "edit", "officer": "R. Menon", "answer": "We are sorry: this is not payable yet."})
    assert result["decision"]["answer"] == "We are sorry: this is not payable yet."
    assert result["decision"]["signed_off_by"] == "R. Menon"


# --------------------------------------------------------------------- send back


def test_send_back_returns_the_draft_to_the_team_without_a_sign_off():
    result = officer_replies({"action": "send_back", "officer": "R. Menon", "feedback": "It was a road accident."})
    assert "signed_off_by" not in result["decision"]
    assert result["officer_sent_back"] is True
    contents = [m.content for m in result["messages"]]
    assert TEAM_TOOK_IT_BACK in contents  # the supervisor ran next
    assert any("CLAIMS OFFICER R. Menon" in c and "It was a road accident." in c for c in contents)
    assert result["officer_notes"] == [{"officer": "R. Menon", "action": "send_back", "feedback": "It was a road accident."}]


def test_send_back_gives_the_writer_a_fresh_set_of_rewrites():
    # The draft reached the officer because compliance gave up on it: rewrites used up, issues still open.
    # Without the reset, the first objection to the revision would skip the writer and go straight back to the officer.
    result = officer_replies(
        {"action": "send_back", "officer": "R. Menon", "feedback": "Check SLV-3.2 again."},
        revisions=MAX_REVISIONS + 1,
        review_issues=["The answer cites SLV-9.9, which was never retrieved."],
    )
    assert result["revisions"] == 0
    assert result["review_issues"] == []


def test_the_officer_sees_only_the_send_backs_on_this_draft():
    old_claim = [
        {"officer": "R. Menon", "action": "send_back", "feedback": "Earlier claim: check the room."},
        {"officer": "R. Menon", "action": "approve"},  # that claim was signed off
    ]
    this_claim = [{"officer": "A. Rao", "action": "send_back", "feedback": "It was an accident."}]
    graph, config = build_review_graph(), {"configurable": {"thread_id": "test"}}
    paused = pause_for_officer(graph, config, officer_notes=old_claim + this_claim, officer_sent_back=True)
    assert paused.interrupts[0].value["send_backs"] == this_claim


# --------------------------------------------------------------------- unclear replies are refused, never approved


@pytest.mark.parametrize(
    "reply",
    [
        "R. Menon",  # the old shortcut: a bare name used to approve
        "NO, do not send this. It was a road accident.",  # ... and so did an objection
        {"officer": "R. Menon", "all_good": "false"},  # no action
        {"action": "reject", "officer": "R. Menon"},  # not an action we know
        {"action": "approve", "officer": ""},  # no name
        {"action": "send_back", "officer": "R. Menon"},  # send back without feedback
        {"action": "edit", "officer": "R. Menon", "answer": "   "},  # edit without an answer
        {"action": "approve", "officer": "   "},  # a name that is only spaces
        # Found by the review panel: an objection attached to an approval was accepted as an approval.
        {"action": "approve", "officer": "R. Menon", "approved": False},  # unknown key
        {"action": "approve", "officer": "R. Menon", "feedback": "NO, do not send this. It was a road accident."},
        {"action": "approve", "officer": "R. Menon", "answer": "A different answer"},  # an edit hidden in an approval
        {"action": "send_back", "officer": "R. Menon", "feedback": "Check it.", "answer": "Also this text"},
        {"action": "edit", "officer": "R. Menon", "answer": "New text", "feedback": "and a send-back?"},
    ],
)
def test_an_unclear_reply_is_refused(reply):
    with pytest.raises(ValidationError):
        OfficerReply.model_validate(reply)


def test_the_graph_stays_paused_when_a_reply_is_refused():
    graph, config = build_review_graph(), {"configurable": {"thread_id": "test"}}
    pause_for_officer(graph, config)
    with pytest.raises(ValidationError):
        graph.invoke(Command(resume="R. Menon"), config)
    still = graph.get_state(config)
    assert still.next == ("human_review",)  # nothing was signed off; a valid reply can still be given
    assert "signed_off_by" not in still.values["decision"]


def test_the_service_layer_refuses_an_unclear_reply_before_the_graph_sees_it():
    with pytest.raises(ValidationError):
        Copilot().reply_as_officer("any-thread", "R. Menon")


def test_a_form_that_says_approve_but_carries_an_objection_is_refused():
    # The UI and CLI build replies with officer_reply(); text typed next to "approve" must not be thrown away.
    with pytest.raises(ValidationError):
        OfficerReply.model_validate(officer_reply("approve", "R. Menon", "NO, do not send this."))
    assert OfficerReply.model_validate(officer_reply("approve", "R. Menon", "")).action == "approve"
