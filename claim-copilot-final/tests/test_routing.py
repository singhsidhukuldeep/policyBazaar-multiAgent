"""Routing functions are plain Python: given a state, they name the next node."""

from langgraph.graph import END

from claim_copilot.graph import MAX_REVISIONS, after_draft, after_review


def decision(verdict="partially_covered"):
    return {"verdict": verdict, "payable_amount": 0, "cited_clauses": [], "answer": "..."}


def test_a_question_for_the_customer_pauses_for_the_customer():
    assert after_draft({"decision": decision("need_more_info")}) == "ask_customer"


def test_every_other_draft_goes_to_compliance():
    for verdict in ("covered", "partially_covered", "not_covered", "info_only", "cannot_answer"):
        assert after_draft({"decision": decision(verdict)}) == "compliance_reviewer"


def test_issues_go_back_to_the_writer_while_rewrites_are_left():
    state = {"decision": decision(), "review_issues": ["wrong amount"], "revisions": MAX_REVISIONS}
    assert after_review(state) == "decision_writer"


def test_issues_that_will_not_go_away_go_to_a_claims_officer():
    state = {"decision": decision(), "review_issues": ["wrong amount"], "revisions": MAX_REVISIONS + 1}
    assert after_review(state) == "human_review"


def test_every_rejection_goes_to_a_claims_officer():
    state = {"decision": decision("not_covered"), "review_issues": [], "revisions": 0}
    assert after_review(state) == "human_review"


def test_an_approved_draft_that_pays_something_is_final():
    state = {"decision": decision("partially_covered"), "review_issues": [], "revisions": 0}
    assert after_review(state) == END


def test_a_revision_the_officer_asked_for_goes_back_to_the_officer():
    state = {"decision": decision("partially_covered"), "review_issues": [], "revisions": 0, "officer_sent_back": True}
    assert after_review(state) == "human_review"


def test_compliance_issues_on_a_revision_still_go_to_the_writer_first():
    state = {"decision": decision(), "review_issues": ["wrong amount"], "revisions": 1, "officer_sent_back": True}
    assert after_review(state) == "decision_writer"
