"""The policy-agent experiment (evals/policy_expert.py), with no key and no network: a fake LangSmith, no model."""

import importlib.util
import io
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from langchain_core.language_models.fake_chat_models import FakeListChatModel

from claim_copilot import config, tools
from claim_copilot.data import load_customers, load_policy_clauses

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("policy_expert_eval", ROOT / "evals" / "policy_expert.py")
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)  # evals/ is not a package, so load the file by its path

QUESTIONS = ev.load_questions()
PREFIX = {"silver": "SLV", "gold": "GLD", "platinum": "PLT"}


# ---------------------------------------------------------------- the questions file is sound


@pytest.mark.parametrize("example", QUESTIONS, ids=lambda e: e["inputs"]["customer_id"] + ":" + e["metadata"]["topic"][:30])
def test_every_expected_clause_exists_and_belongs_to_the_customers_plan(example):
    customer = load_customers()[example["inputs"]["customer_id"]]  # the customer exists
    plan = customer["policy"]["plan_id"]
    existing = {doc.metadata["clause_id"] for doc in load_policy_clauses() if doc.metadata["plan_id"] == plan}
    expected = example["outputs"]["expected_clauses"]
    assert expected, "a question must expect at least one clause"
    for clause_id in expected:
        assert clause_id in existing, f"{clause_id} is not a clause of the {plan} plan"
        assert clause_id.startswith(PREFIX[plan] + "-")
    assert example["metadata"]["plan"] == plan


def test_no_two_questions_are_the_same_question():
    keys = [ev.question_key(q["inputs"]) for q in QUESTIONS]
    assert len(keys) == len(set(keys))


# ---------------------------------------------------------------- clause_recall


@pytest.mark.parametrize(
    "expected, found, score",
    [
        (["A", "B"], ["A", "B"], 1.0),
        (["A", "B"], ["B", "C", "D"], 0.5),
        (["A", "B"], [], 0.0),
        (["A", "B"], ["A", "B", "X", "Y"], 1.0),  # extra clauses neither help nor cost
        (["A", "A"], ["A"], 1.0),
    ],
)
def test_clause_recall(expected, found, score):
    assert ev.clause_recall(expected, found) == score


def test_a_question_with_no_expected_clauses_is_an_error_not_a_free_point():
    with pytest.raises(ValueError):
        ev.clause_recall([], ["A"])


def test_the_recall_evaluator_names_what_is_missing():
    result = ev.recall_evaluator({"clauses_found": ["SLV-3.2"]}, {"expected_clauses": ["SLV-3.2", "SLV-4.4"]})
    assert result["key"] == "clause_recall" and result["score"] == 0.5 and "SLV-4.4" in result["comment"]


# ---------------------------------------------------------------- what the agent is given and returns


def test_the_customer_record_is_written_from_customers_json():
    record = ev.customer_record("CUST-1001")
    assert record.startswith("CUSTOMER RECORD")
    assert "plan_id: silver" in record and "Rs 500000" in record
    assert "policy age: 36 completed months" in record
    for member in load_customers()["CUST-1001"]["members"]:
        assert member["name"] in record


def test_the_agent_is_run_like_the_graph_runs_it(monkeypatch):
    seen = {}

    def fake_node(state):
        seen["state"] = state
        return {"messages": [SimpleNamespace(text="POLICY FINDINGS ...")], "retrieved_clauses": ["SLV-3.2", "SLV-999"]}

    monkeypatch.setattr(ev, "call_policy_expert", fake_node)
    out = ev.run_policy_agent({"question": "Knee?", "customer_id": "CUST-1001"})
    question, record = seen["state"]["messages"]
    assert question.content == "Knee?" and record.name == "customer_agent" and "silver" in record.content
    assert seen["state"]["customer_id"] == "CUST-1001"
    assert out["report"] == "POLICY FINDINGS ..." and out["clauses_found"] == ["SLV-3.2", "SLV-999"]
    [text] = out["clause_texts"]  # only the real clause has text; an invented ID gets none
    real = next(
        d.page_content
        for d in load_policy_clauses()
        if d.metadata["plan_id"] == "silver" and d.metadata["clause_id"] == "SLV-3.2"
    )
    assert text == real


# ---------------------------------------------------------------- the dataset: uploaded once, only added to


class FakeLangSmith:
    def __init__(self, existing=None):
        self.datasets = {ev.DATASET: list(existing)} if existing is not None else {}
        self.created = []
        self.evaluate_kwargs = None

    def has_dataset(self, dataset_name):
        return dataset_name in self.datasets

    def create_dataset(self, name, description=None):
        self.datasets[name] = []
        self.created.append(name)

    def list_examples(self, dataset_name):
        return [SimpleNamespace(inputs=q["inputs"]) for q in self.datasets[dataset_name]]

    def create_examples(self, dataset_name, examples):
        self.datasets[dataset_name] += list(examples)

    def update_examples(self, *a, **k):
        pytest.fail("an existing example must never be updated")

    update_example = delete_example = delete_examples = delete_dataset = update_examples


def test_the_first_run_creates_the_dataset_and_uploads_every_question():
    client = FakeLangSmith()
    assert ev.sync_dataset(client, QUESTIONS) == (len(QUESTIONS), len(QUESTIONS))
    assert client.created == [ev.DATASET] and client.datasets[ev.DATASET] == QUESTIONS


def test_a_later_run_uploads_nothing_when_nothing_is_new():
    client = FakeLangSmith(existing=QUESTIONS)
    assert ev.sync_dataset(client, QUESTIONS) == (0, len(QUESTIONS))
    assert client.created == [] and len(client.datasets[ev.DATASET]) == len(QUESTIONS)


def test_a_later_run_adds_only_the_new_questions_and_touches_nothing_else():
    client = FakeLangSmith(existing=QUESTIONS[:7])
    brand_new = {"inputs": {"question": "A new one?", "customer_id": "CUST-1001"}, "outputs": {"expected_clauses": ["SLV-3.2"]}}
    assert ev.sync_dataset(client, [*QUESTIONS, brand_new]) == (len(QUESTIONS) - 7 + 1, len(QUESTIONS) + 1)
    assert client.datasets[ev.DATASET][7:] == [*QUESTIONS[7:], brand_new]  # update and delete would fail the test


def test_syncing_never_changes_the_questions_file():
    before = ev.QUESTIONS_FILE.read_bytes()
    ev.sync_dataset(FakeLangSmith(), ev.load_questions())
    assert ev.QUESTIONS_FILE.read_bytes() == before


# ---------------------------------------------------------------- the experiment's settings


def test_the_judge_never_follows_the_agents_model(monkeypatch):
    monkeypatch.setattr(config, "_connection", lambda: {"api_key": "not-a-real-key"})
    monkeypatch.setattr(config, "JUDGE_MODEL", "judge-model")
    monkeypatch.setattr(config, "MODEL", "agent-model-one")
    first = config.get_judge_llm()
    monkeypatch.setattr(config, "MODEL", "agent-model-two")
    second = config.get_judge_llm()
    assert first.model_name == second.model_name == "judge-model"
    assert config.get_llm().model_name == "agent-model-two"  # and the agents still follow MODEL


def test_the_experiment_stores_model_clauses_per_search_prompt_hash_and_judge(monkeypatch):
    monkeypatch.setattr(config, "MODEL", "agent-model")
    monkeypatch.setattr(config, "JUDGE_MODEL", "judge-model")
    client = SimpleNamespace(evaluate=lambda *args, **kwargs: SimpleNamespace(args=args, kwargs=kwargs))
    results, metadata = ev.run_experiment(client, "my-run", judge_llm=FakeListChatModel(responses=["x"]))
    assert metadata == results.kwargs["metadata"]
    assert metadata == {
        "model": "agent-model",
        "clauses_per_search": tools.CLAUSES_PER_SEARCH,
        "prompt_hash": ev.prompt_hash(),
        "judge_model": "judge-model",
    }
    assert results.kwargs["experiment_prefix"] == "my-run" and results.kwargs["data"] == ev.DATASET
    assert len(results.kwargs["evaluators"]) == 3  # recall, correctness, groundedness


def test_the_prompt_hash_is_short_stable_and_follows_the_prompt(monkeypatch):
    first = ev.prompt_hash()
    assert len(first) == 8 and first == ev.prompt_hash()
    monkeypatch.setattr(ev, "POLICY_PROMPT", ev.POLICY_PROMPT + " One more sentence.")
    assert ev.prompt_hash() != first


def test_the_search_tool_returns_the_number_of_clauses_we_record(monkeypatch):
    asked = {}

    class FakeStore:
        def similarity_search(self, query, k, filter):
            asked["k"] = k
            return []

    monkeypatch.setattr(tools, "get_vector_store", lambda: FakeStore())
    monkeypatch.setattr(tools, "CLAUSES_PER_SEARCH", 7)
    tools.search_policy_wording.invoke({"query": "waiting period", "plan_id": "silver"})
    assert asked["k"] == 7


# ---------------------------------------------------------------- what is printed


def row(**overrides):
    base = {
        "question": "Knee?",
        "customer_id": "CUST-1001",
        "expected": ["SLV-3.2", "SLV-4.4"],
        "found": ["SLV-3.2"],
        "scores": {
            "clause_recall": (0.5, "missing: SLV-4.4"),
            "correctness": (1.0, "ok"),
            "groundedness": (0.4, "invented a number"),
        },
        "failed": False,
    }
    return {**base, **overrides}


def test_the_report_has_averages_and_only_the_examples_that_lost_points():
    perfect = row(question="Perfect?", found=["SLV-3.2", "SLV-4.4"], scores={m: (1.0, "") for m in ev.METRICS})
    text = ev.format_report("run-abc", {"model": "m"}, [row(), perfect])
    flat = " ".join(text.split())  # the column padding is not what is being tested
    assert "clause_recall 0.75" in flat and "correctness 1.00" in flat and "groundedness 0.70" in flat
    assert "Examples that lost points: 1" in text
    assert "Knee?" in text and "Perfect?" not in text
    assert "clause_recall: 0.50  missing: SLV-4.4" in text  # a recall loss is shown with the clause that was missed
    assert "invented a number" in text and "model=m" in text


def test_a_failed_run_is_listed_not_hidden():
    text = ev.format_report("r", {}, [row(failed=True, scores={})])
    assert "Examples that lost points: 1" in text and "the run failed" in text and "not scored" in text


def test_collect_rows_reads_the_experiment_results():
    result = SimpleNamespace(key="clause_recall", score=1.0, comment="found every expected clause")
    item = {
        "run": SimpleNamespace(outputs={"clauses_found": ["A"]}, error=None),
        "example": SimpleNamespace(inputs={"question": "Q", "customer_id": "C"}, outputs={"expected_clauses": ["A"]}),
        "evaluation_results": {"results": [result]},
    }
    [collected] = ev.collect_rows([item])
    assert collected["found"] == ["A"] and collected["scores"] == {"clause_recall": (1.0, "found every expected clause")}


def test_the_command_prints_on_a_windows_console(monkeypatch):
    """A cp1252 console cannot show the rupee sign or an arrow; the command must still print and exit 0."""
    console = io.TextIOWrapper(io.BytesIO(), encoding="cp1252", errors="strict")
    monkeypatch.setattr(sys, "stdout", console)
    monkeypatch.setitem(sys.modules, "langsmith", SimpleNamespace(Client=lambda: FakeLangSmith()))
    monkeypatch.setattr(ev, "run_experiment", lambda client, name: (SimpleNamespace(experiment_name="run-1"), {"model": "m"}))
    monkeypatch.setattr(ev, "collect_rows", lambda results: [row(question="Rs ₹4,00,000 → knee?")])
    assert ev.main(["run"]) == 0
    console.flush()
    assert b"knee?" in console.buffer.getvalue()


def test_the_command_exits_non_zero_with_a_clear_message_when_langsmith_fails(monkeypatch, capsys):
    def broken():
        raise RuntimeError("LANGSMITH_API_KEY is missing")

    monkeypatch.setitem(sys.modules, "langsmith", SimpleNamespace(Client=broken))
    assert ev.main(["run"]) == 1
    assert "LANGSMITH_API_KEY is missing" in capsys.readouterr().err


def test_each_judge_is_given_the_right_things(monkeypatch):
    """Correctness compares the report with the reference answer; groundedness compares it with the clause texts."""
    calls = {}

    def fake_judge_factory(*, prompt, feedback_key, judge, continuous):
        assert continuous is True and judge == "the-judge"
        return lambda **kwargs: calls.setdefault(feedback_key, kwargs) or {"key": feedback_key, "score": 1}

    monkeypatch.setattr(ev, "create_llm_as_judge", fake_judge_factory)
    correctness, groundedness = ev.make_judges("the-judge")
    outputs = {"report": "THE REPORT", "clause_texts": ["clause one", "clause two"]}
    correctness({"question": "THE QUESTION"}, outputs, {"reference_answer": "THE REFERENCE"})
    groundedness(outputs)
    assert calls["correctness"] == {"inputs": "THE QUESTION", "outputs": "THE REPORT", "reference_outputs": "THE REFERENCE"}
    assert calls["groundedness"] == {"context": "clause one\n\nclause two", "outputs": "THE REPORT"}
