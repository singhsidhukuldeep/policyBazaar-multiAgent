"""The compliance reviewer's rule-based checks need no model, so they are tested exactly."""

from claim_copilot.compliance import rule_based_issues

GOOD = {
    "decision": {
        "verdict": "partially_covered",
        "payable_amount": 200000,
        "cited_clauses": ["SLV-4.1", "SLV-4.4"],
        "answer": "...",
    },
    "retrieved_clauses": ["SLV-3.2", "SLV-4.1", "SLV-4.2", "SLV-4.4"],
    "estimate": {"eligible": True, "payable_amount": 200000, "customer_pays": 200000, "steps": []},
}


def test_a_sound_decision_has_no_issues():
    assert rule_based_issues(GOOD) == []


def test_a_clause_nobody_retrieved_is_flagged():
    state = {**GOOD, "decision": {**GOOD["decision"], "cited_clauses": ["SLV-9.9"]}}
    issues = rule_based_issues(state)
    assert len(issues) == 1 and "SLV-9.9" in issues[0]


def test_an_amount_that_differs_from_the_calculator_is_flagged():
    state = {**GOOD, "decision": {**GOOD["decision"], "payable_amount": 400000}}
    issues = rule_based_issues(state)
    assert len(issues) == 1 and "400000" in issues[0] and "200000" in issues[0]


def test_an_amount_with_no_calculation_behind_it_is_flagged():
    state = {**GOOD, "estimate": None}
    issues = rule_based_issues(state)
    assert len(issues) == 1 and "no calculator result" in issues[0]


def test_info_only_answers_are_not_compared_with_an_old_estimate():
    state = {**GOOD, "decision": {"verdict": "info_only", "payable_amount": 0, "cited_clauses": ["SLV-3.2"], "answer": "..."}}
    assert rule_based_issues(state) == []


def test_a_send_back_without_a_note_to_the_officer_is_flagged():
    state = {**GOOD, "officer_feedback": "road accident"}
    issues = rule_based_issues(state)
    assert len(issues) == 1 and "note_to_officer" in issues[0]


def test_a_send_back_with_a_note_to_the_officer_is_fine():
    state = {
        **GOOD,
        "officer_feedback": "road accident",
        "decision": {**GOOD["decision"], "note_to_officer": "Waiting period waived."},
    }
    assert rule_based_issues(state) == []
