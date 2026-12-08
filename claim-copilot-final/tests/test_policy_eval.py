"""Offline checks of the policy agent evaluation: the dataset itself, and the code evaluator.

A wrong reference makes every experiment wrong, so the test set gets tests of its own.
"""

from langchain_core.messages import AIMessage

from claim_copilot import specialists
from claim_copilot.data import load_customers, load_policy_clauses
from evals import policy_expert as ev

PLAN_PREFIX = {"silver": "SLV", "gold": "GLD", "platinum": "PLT"}


def test_every_example_has_the_shape_langsmith_expects():
    examples = ev.load_examples()
    assert 5 <= len(examples) <= 20  # small on purpose: every experiment runs all of them
    for example in examples:
        assert set(example) == {"inputs", "outputs", "metadata"}
        assert example["inputs"]["question"].strip()
        assert example["outputs"]["expected_clauses"]
        assert example["outputs"]["reference_answer"].strip()
    questions = [example["inputs"]["question"] for example in examples]
    assert len(questions) == len(set(questions))  # the dataset sync matches examples by question


def test_every_expected_clause_exists_in_the_customers_own_plan():
    clause_ids = {clause.metadata["clause_id"] for clause in load_policy_clauses()}
    customers = load_customers()
    for example in ev.load_examples():
        plan_id = customers[example["inputs"]["customer_id"]]["policy"]["plan_id"]
        for clause_id in example["outputs"]["expected_clauses"]:
            assert clause_id in clause_ids, f"{clause_id} is not in the policy wordings"
            assert clause_id.startswith(PLAN_PREFIX[plan_id]), f"{clause_id} is not from the {plan_id} plan"
            assert clause_id in example["outputs"]["reference_answer"], f"the reference answer never cites {clause_id}"


def test_customer_record_names_the_plan_the_search_needs():
    record = ev.customer_record("CUST-1004")
    assert record.startswith("CUSTOMER RECORD")
    assert "plan_id: gold" in record
    assert "Imran Khan, spouse, age 66" in record


def test_clause_recall_is_the_share_of_expected_clauses_found():
    reference = {"expected_clauses": ["SLV-3.2", "SLV-4.1", "SLV-4.2", "SLV-4.4"]}
    assert ev.clause_recall({"clause_ids": ["SLV-3.2", "SLV-4.1", "SLV-4.2", "SLV-4.4", "SLV-4.5"]}, reference) == 1.0
    assert ev.clause_recall({"clause_ids": ["SLV-3.2", "SLV-9.9"]}, reference) == 0.25
    assert ev.clause_recall({"clause_ids": []}, reference) == 0.0


def test_the_target_runs_the_real_node_and_returns_what_the_judges_need(monkeypatch):
    seen = {}

    def fake_node(state):
        seen["state"] = state
        return {"messages": [AIMessage("POLICY FINDINGS\n- SLV-5.2: dental is not payable")], "retrieved_clauses": ["SLV-5.2"]}

    monkeypatch.setattr(ev, "call_policy_expert", fake_node)
    out = ev.ask_policy_expert({"question": "I need a root canal.", "customer_id": "CUST-1006"})

    question, record = seen["state"]["messages"]
    assert question.text == "I need a root canal."
    assert record.name == "customer_agent" and "plan_id: silver" in record.text
    assert out["clause_ids"] == ["SLV-5.2"]
    assert out["findings"].startswith("POLICY FINDINGS")
    assert "SLV-5.2: Dental treatment" in out["context"]  # the judge sees the clause text, not just its ID
    assert ev.call_policy_expert is not specialists.call_policy_expert  # the fake was used, no model call


def test_settings_record_what_an_experiment_tested():
    settings = ev.agent_settings()
    assert settings["agent"] == "policy_expert"
    assert settings["clauses_per_search"] == 4
    assert len(settings["prompt_version"]) == 8
