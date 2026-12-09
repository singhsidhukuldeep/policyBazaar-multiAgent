"""Measure the policy agent on its own, as a LangSmith experiment.

    uv run python evals/policy_expert.py NAME

Runs the real `policy_expert` node, the way the graph does, on every question in `evals/policy_questions.json`
and scores it:
  clause_recall  plain code: how many of the expected clauses the agent found
  correctness    an openevals judge: is the report right, compared with the reference answer
  groundedness   an openevals judge: is every claim in the report supported by the clauses it retrieved

The questions file is only ever read. It is uploaded once as the dataset below; later runs add only questions that
are not in the dataset yet. An example is never updated or deleted, so a question edited in the file shows up as a
new example and the old one stays. The judge model is JUDGE_MODEL, which is independent of MODEL.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

from langchain_core.messages import AIMessage, HumanMessage
from openevals.llm import create_llm_as_judge
from openevals.prompts import CORRECTNESS_PROMPT, RAG_GROUNDEDNESS_PROMPT

from claim_copilot import config
from claim_copilot.data import load_customers, load_policy_clauses
from claim_copilot.specialists import POLICY_PROMPT, call_policy_expert
from claim_copilot.tools import CLAUSES_PER_SEARCH, search_policy_wording

DATASET = "claim-copilot-policy-agent"
QUESTIONS_FILE = Path(__file__).with_name("policy_questions.json")
METRICS = ("clause_recall", "correctness", "groundedness")
TRIM = 300  # characters of a judge's comment shown in the report


# ---------------------------------------------------------------------------
# The dataset: uploaded once, only ever added to
# ---------------------------------------------------------------------------


def load_questions() -> list[dict]:
    return json.loads(QUESTIONS_FILE.read_text(encoding="utf-8"))  # read only: this file is written by people


def question_key(inputs: dict) -> str:
    """What makes a question the same question: its text and the customer asking."""
    return hashlib.sha256(f"{inputs['question']}\n{inputs['customer_id']}".encode()).hexdigest()[:12]


def sync_dataset(client, questions: list[dict]) -> tuple[int, int]:
    """Create the dataset if it is missing and add the questions it does not have. Returns (added, total)."""
    if client.has_dataset(dataset_name=DATASET):
        known = {question_key(example.inputs) for example in client.list_examples(dataset_name=DATASET)}
    else:
        client.create_dataset(DATASET, description="Questions for the policy agent, from evals/policy_questions.json")
        known = set()
    new = [q for q in questions if question_key(q["inputs"]) not in known]
    if new:
        client.create_examples(dataset_name=DATASET, examples=new)
    return len(new), len(known) + len(new)


# ---------------------------------------------------------------------------
# The run: the real policy agent node, fed the way the graph feeds it
# ---------------------------------------------------------------------------


def customer_record(customer_id: str) -> str:
    """The CUSTOMER RECORD message, written by code from customers.json instead of by the customer agent.

    It lists every insured member: the policy agent only needs the plan, so we do not guess which member is meant."""
    customer = load_customers()[customer_id]
    policy = customer["policy"]
    lines = [
        "CUSTOMER RECORD",
        f"- Plan: {policy['plan_name']} (plan_id: {policy['plan_id']})",
        f"- Sum insured: Rs {policy['sum_insured']}; still available this policy year: Rs {policy['available_sum_insured']}",
        f"- Policy start date: {policy['policy_start_date']}; policy age: {policy['policy_age_months']} completed months; cover: {policy['cover']}",
        "- Insured members:",
    ]
    for member in customer["members"]:
        lines.append(f"  - {json.dumps(member, ensure_ascii=False)}")
    return "\n".join(lines)


def clause_texts(plan_id: str, clause_ids: list[str]) -> list[str]:
    """The wording of each clause, from the policy files by plan and clause ID (never from model text)."""
    wording = {doc.metadata["clause_id"]: doc.page_content for doc in load_policy_clauses() if doc.metadata["plan_id"] == plan_id}
    return [wording[clause_id] for clause_id in clause_ids if clause_id in wording]


def run_policy_agent(inputs: dict) -> dict:
    """The experiment's target: what the policy agent reported, which clauses it found, and what they say."""
    customer_id = inputs["customer_id"]
    state = {
        "messages": [HumanMessage(inputs["question"]), AIMessage(customer_record(customer_id), name="customer_agent")],
        "customer_id": customer_id,
    }
    update = call_policy_expert(state)
    found = update["retrieved_clauses"]
    plan_id = load_customers()[customer_id]["policy"]["plan_id"]
    return {"report": update["messages"][-1].text, "clauses_found": found, "clause_texts": clause_texts(plan_id, found)}


# ---------------------------------------------------------------------------
# The three scores
# ---------------------------------------------------------------------------


def clause_recall(expected: list[str], found: list[str]) -> float:
    """The share of expected clauses the agent found. Extra clauses neither help nor cost."""
    if not expected:
        raise ValueError("A question with no expected clauses cannot be scored for recall.")
    return len(set(expected) & set(found)) / len(set(expected))


def recall_evaluator(outputs: dict, reference_outputs: dict) -> dict:
    expected, found = reference_outputs["expected_clauses"], outputs["clauses_found"]
    missing = sorted(set(expected) - set(found))
    return {
        "key": "clause_recall",
        "score": clause_recall(expected, found),
        "comment": f"missing: {', '.join(missing)}" if missing else "found every expected clause",
    }


def make_judges(judge_llm) -> list:
    correctness = create_llm_as_judge(prompt=CORRECTNESS_PROMPT, feedback_key="correctness", judge=judge_llm, continuous=True)
    groundedness = create_llm_as_judge(
        prompt=RAG_GROUNDEDNESS_PROMPT, feedback_key="groundedness", judge=judge_llm, continuous=True
    )

    def correctness_evaluator(inputs: dict, outputs: dict, reference_outputs: dict) -> dict:
        return correctness(
            inputs=inputs["question"], outputs=outputs["report"], reference_outputs=reference_outputs["reference_answer"]
        )

    def groundedness_evaluator(outputs: dict) -> dict:
        return groundedness(context="\n\n".join(outputs["clause_texts"]), outputs=outputs["report"])

    return [correctness_evaluator, groundedness_evaluator]


# ---------------------------------------------------------------------------
# The experiment, and what it prints
# ---------------------------------------------------------------------------


def prompt_hash() -> str:
    """A short fingerprint of what the policy agent is told: its prompt and the search tool's description."""
    return hashlib.sha256(f"{POLICY_PROMPT}\n{search_policy_wording.description}".encode()).hexdigest()[:8]


def experiment_metadata() -> dict:
    return {
        "model": config.MODEL,
        "clauses_per_search": CLAUSES_PER_SEARCH,
        "prompt_hash": prompt_hash(),
        "judge_model": config.JUDGE_MODEL,
    }


def collect_rows(results) -> list[dict]:
    """One row per example: what was asked, what was found, and each score with the judge's comment."""
    rows = []
    for item in results:
        outputs = item["run"].outputs or {}
        scores = {r.key: (r.score, r.comment) for r in item["evaluation_results"]["results"]}
        rows.append(
            {
                "question": item["example"].inputs["question"],
                "customer_id": item["example"].inputs["customer_id"],
                "expected": item["example"].outputs["expected_clauses"],
                "found": outputs.get("clauses_found", []),
                "scores": scores,
                "failed": item["run"].error is not None,
            }
        )
    return rows


def format_report(name: str, metadata: dict, rows: list[dict]) -> str:
    """Averages per metric, then every example that lost points. Plain ASCII, so any console prints it."""
    lines = [f"Experiment: {name}", "Settings  : " + ", ".join(f"{k}={v}" for k, v in metadata.items()), ""]
    lines.append(f"Averages over {len(rows)} questions")
    for metric in METRICS:
        values = [row["scores"][metric][0] for row in rows if row["scores"].get(metric, (None,))[0] is not None]
        average = f"{sum(values) / len(values):.2f}" if values else "n/a"
        lines.append(f"  {metric:<14}{average}   ({len(values)} scored)")
    losers = [
        r for r in rows if r["failed"] or any(not s or s[0] is None or s[0] < 1 for s in (r["scores"].get(m) for m in METRICS))
    ]
    lines += ["", f"Examples that lost points: {len(losers)}"]
    for row in losers:
        lines.append(f"\n- {row['customer_id']}: {row['question'][:110]}")
        if row["failed"]:
            lines.append("    the run failed; see the experiment in LangSmith")
        lines.append(f"    expected: {', '.join(row['expected'])}   found: {', '.join(row['found']) or 'none'}")
        for metric in METRICS:
            score, comment = row["scores"].get(metric, (None, None))
            if score is None:
                lines.append(f"    {metric}: not scored")
            elif score < 1:
                lines.append(f"    {metric}: {score:.2f}  {(comment or '').strip()[:TRIM]}")
    return "\n".join(lines)


def run_experiment(client, name: str, judge_llm=None):
    judge_llm = judge_llm or config.get_judge_llm()
    metadata = experiment_metadata()
    results = client.evaluate(
        run_policy_agent,
        data=DATASET,
        evaluators=[recall_evaluator, *make_judges(judge_llm)],
        experiment_prefix=name,
        metadata=metadata,
        max_concurrency=4,
    )
    return results, metadata


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Windows consoles and pipes default to a narrower encoding

    parser = argparse.ArgumentParser(description="Measure the policy agent with a LangSmith experiment.")
    parser.add_argument("name", help="a name for the experiment; LangSmith adds a short suffix to keep it unique")
    args = parser.parse_args(argv)

    try:
        from langsmith import Client

        client = Client()
        added, total = sync_dataset(client, load_questions())
        print(f"Dataset {DATASET}: {added} question(s) added, {total} in total.")
        results, metadata = run_experiment(client, args.name)
        print(format_report(results.experiment_name, metadata, collect_rows(results)))
    except Exception as error:  # a missing key or an unreachable LangSmith: say so plainly, exit non-zero
        print(f"Error: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
