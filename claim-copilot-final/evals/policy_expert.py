"""Evaluate the policy agent (`policy_expert`) on its own, as a LangSmith experiment.

    uv run python -m evals.policy_expert baseline         # experiment 1
    uv run python -m evals.policy_expert two-clauses      # experiment 2, after changing one thing

An experiment runs a target over every example of a dataset, scores every output with evaluators,
and keeps it all in LangSmith, where two experiments can be compared side by side.

- dataset:    evals/policy_questions.json, uploaded once as the LangSmith dataset DATASET_NAME
- target:     the policy agent's node, given what it sees in the team conversation
- evaluators: clause_recall (code), correctness and groundedness (LLM judges from openevals)

The judge model is JUDGE_MODEL, fixed apart from MODEL, so two experiments differ only in the agent.
Each experiment records the agent's settings as metadata, so the dashboard shows what changed.
"""

import argparse
import hashlib
import json
import os
import sys
from functools import lru_cache
from pathlib import Path

from langchain_core.messages import AIMessage, HumanMessage

from claim_copilot import tools
from claim_copilot.config import JUDGE_MODEL, MODEL, get_judge_llm
from claim_copilot.data import load_customers, load_policy_clauses
from claim_copilot.formatting import format_inr
from claim_copilot.specialists import POLICY_PROMPT, call_policy_expert

DATASET_NAME = "claim-copilot-policy-agent"
DATASET_FILE = Path(__file__).with_name("policy_questions.json")


def load_examples() -> list[dict]:
    """The examples, in LangSmith's shape: inputs, outputs (the reference) and metadata."""
    return json.loads(DATASET_FILE.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# The target
# ---------------------------------------------------------------------------


def customer_record(customer_id: str) -> str:
    """The CUSTOMER RECORD report, written from the data instead of by the customer agent,
    so that a weak score points at the policy agent and nothing else."""
    customer = load_customers()[customer_id]
    policy = customer["policy"]
    lines = [
        "CUSTOMER RECORD",
        f"- Plan: {policy['plan_name']} (plan_id: {policy['plan_id']})",
        f"- Sum insured: Rs {format_inr(policy['sum_insured'])}; available this policy year: Rs {format_inr(policy['available_sum_insured'])}",
        f"- Policy start date: {policy['policy_start_date']}; {policy['policy_age_months']} completed months; cover {policy['cover']}",
    ]
    for member in customer["members"]:
        lines.append(
            f"- Insured: {member['name']}, {member['relation']}, age {member['age']}, declared conditions: {member['declared_conditions']}"
        )
    return "\n".join(lines)


@lru_cache
def clause_texts() -> dict[str, str]:
    """Clause ID -> clause text, to show a judge what the searches returned."""
    return {clause.metadata["clause_id"]: clause.page_content for clause in load_policy_clauses()}


def ask_policy_expert(inputs: dict) -> dict:
    """The target: run the policy agent's node exactly as the team graph runs it."""
    team_so_far = [
        HumanMessage(inputs["question"]),
        AIMessage(customer_record(inputs["customer_id"]), name="customer_agent"),
    ]
    update = call_policy_expert({"messages": team_so_far})
    clause_ids = update["retrieved_clauses"]
    return {
        "findings": update["messages"][-1].text,  # the POLICY FINDINGS report the team would read
        "clause_ids": clause_ids,  # every clause its searches returned
        "context": "\n\n".join(clause_texts()[clause_id] for clause_id in clause_ids),
    }


# ---------------------------------------------------------------------------
# The evaluators. LangSmith passes each one the arguments it names:
# inputs, outputs (the target's) and reference_outputs (the dataset's).
# ---------------------------------------------------------------------------


def clause_recall(outputs: dict, reference_outputs: dict) -> float:
    """Code: the share of the clauses that decide the question which the searches returned. 1.0 = all of them."""
    expected = reference_outputs["expected_clauses"]
    return sum(clause_id in outputs["clause_ids"] for clause_id in expected) / len(expected)


@lru_cache
def _judges() -> dict:
    """Two ready-made judges from openevals. Built on first use, so importing this file needs no key."""
    from openevals.llm import create_llm_as_judge
    from openevals.prompts import CORRECTNESS_PROMPT, RAG_GROUNDEDNESS_PROMPT

    judge = get_judge_llm()
    return {
        "correctness": create_llm_as_judge(prompt=CORRECTNESS_PROMPT, judge=judge, feedback_key="correctness"),
        "groundedness": create_llm_as_judge(prompt=RAG_GROUNDEDNESS_PROMPT, judge=judge, feedback_key="groundedness"),
    }


def correctness(inputs: dict, outputs: dict, reference_outputs: dict) -> dict:
    """LLM judge: does the report agree with the reference answer that a person wrote?"""
    return _judges()["correctness"](
        inputs=inputs["question"], outputs=outputs["findings"], reference_outputs=reference_outputs["reference_answer"]
    )


def groundedness(outputs: dict) -> dict:
    """LLM judge: is every statement in the report supported by the clauses the searches returned?"""
    return _judges()["groundedness"](context=outputs["context"], outputs=outputs["findings"])


EVALUATORS = [clause_recall, correctness, groundedness]


# ---------------------------------------------------------------------------
# Running an experiment
# ---------------------------------------------------------------------------


def agent_settings() -> dict:
    """What this experiment tested, stored with it. prompt_version changes whenever POLICY_PROMPT does."""
    return {
        "agent": "policy_expert",
        "model": MODEL,
        "clauses_per_search": tools.CLAUSES_PER_SEARCH,
        "prompt_version": hashlib.sha256(POLICY_PROMPT.encode("utf-8")).hexdigest()[:8],
        "judge_model": JUDGE_MODEL,
    }


def sync_dataset(client) -> None:
    """Upload the dataset the first time; later, add any example that is new in the file.
    LangSmith keeps a version per change, and every experiment records the version it ran on."""
    examples = load_examples()
    if not client.has_dataset(dataset_name=DATASET_NAME):
        dataset = client.create_dataset(
            DATASET_NAME,
            description="Policy questions for the policy agent, with the clauses that decide them and a reference answer.",
        )
        client.create_examples(dataset_id=dataset.id, examples=examples)
        print(f"Created the dataset '{DATASET_NAME}' with {len(examples)} examples.")
        return
    known = {example.inputs["question"] for example in client.list_examples(dataset_name=DATASET_NAME)}
    new = [example for example in examples if example["inputs"]["question"] not in known]
    if new:
        client.create_examples(dataset_name=DATASET_NAME, examples=new)
        print(f"Added {len(new)} new example(s) to the dataset '{DATASET_NAME}'.")


def summarise(results) -> dict[str, float]:
    """Average each score, and list the examples that lost points, with the judge's reason."""
    scores: dict[str, list[float]] = {}
    for row in results:
        topic = row["example"].metadata.get("topic", row["example"].inputs["question"])
        lost = []
        for result in row["evaluation_results"]["results"]:
            if result.score is None:
                continue
            scores.setdefault(result.key, []).append(float(result.score))
            if float(result.score) < 1:
                reason = " ".join((result.comment or "").split())[:220]
                lost.append(f"    {result.key} = {float(result.score):.2f}  {reason}")
        if lost:
            print(f"\n  {topic}")
            print("\n".join(lost))
    averages = {key: sum(values) / len(values) for key, values in scores.items()}
    print("\nAverages over", len(next(iter(scores.values()), [])), "examples:")
    for key, value in averages.items():
        print(f"  {key:15s} {value:.2f}")
    return averages


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Windows terminals and pipes
    parser = argparse.ArgumentParser(prog="python -m evals.policy_expert", description="Run one experiment on the policy agent.")
    parser.add_argument("name", help="a short name for what this experiment tests, for example baseline or two-clauses")
    args = parser.parse_args(argv)

    if not os.environ.get("LANGSMITH_API_KEY", "").strip():
        print("Error: LANGSMITH_API_KEY is empty. Experiments are stored in LangSmith: fill it in .env.", file=sys.stderr)
        return 1

    from langsmith import Client

    client = Client()
    sync_dataset(client)
    settings = agent_settings()
    print("Testing the policy agent with", ", ".join(f"{key}={value}" for key, value in settings.items()))
    results = client.evaluate(
        ask_policy_expert,
        data=DATASET_NAME,
        evaluators=EVALUATORS,
        experiment_prefix=f"policy-expert-{args.name}",
        description=f"Policy agent: {args.name}",
        metadata=settings,
        max_concurrency=4,
    )
    summarise(results)
    print(f"\nExperiment: {results.experiment_name}")
    print("Open LangSmith > Datasets & Experiments >", DATASET_NAME, "to see it, and compare it with earlier experiments.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
