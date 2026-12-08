"""The tools: the Python functions the agents are allowed to call.

- policy_expert:   search_policy_wording
- customer_agent:  get_policy_details, get_insured_members
- claim_estimator: calculate_claim_payable

A tool's signature and docstring are what the model reads to decide when and how to call it,
so they are written for that reader.
"""

import json
from dataclasses import dataclass
from typing import Literal

from langchain.tools import ToolRuntime, tool

from claim_copilot.data import get_vector_store, load_customers

# ---------------------------------------------------------------------------
# Policy search
# ---------------------------------------------------------------------------


CLAUSES_PER_SEARCH = 4


@tool(response_format="content_and_artifact")
def search_policy_wording(query: str, plan_id: Literal["silver", "gold", "platinum"]):
    """Search the policy wording of one Chhatri health plan and return the most relevant clauses.

    query: what to look for, phrased the way a policy document would say it,
        for example "waiting period for joint replacement surgery".
    plan_id: the customer's plan. Clauses from other plans do not apply to them.
    """
    hits = get_vector_store().similarity_search(
        query, k=CLAUSES_PER_SEARCH, filter=lambda doc: doc.metadata["plan_id"] == plan_id
    )
    text = "\n\n".join(doc.page_content for doc in hits)
    clause_ids = [doc.metadata["clause_id"] for doc in hits]
    # content (text) goes to the model; the artifact (clause IDs) stays with our code,
    # so the compliance reviewer can check that every cited clause was really retrieved.
    return text, clause_ids


# ---------------------------------------------------------------------------
# Customer records
#
# The customer comes from the login, never from the model. These tools take no customer_id argument:
# they read it from the run's context, which our code sets (see specialists.call_customer_agent).
# A question that names another customer's ID therefore cannot reach that customer's records.
# ---------------------------------------------------------------------------


@dataclass
class LoggedInCustomer:
    """Who is asking. Set by our code from the login; the model cannot see or change it."""

    customer_id: str


@tool
def get_policy_details(runtime: ToolRuntime[LoggedInCustomer]) -> dict:
    """Look up the logged-in customer's health policy: plan, sum insured, policy start date, how many months
    the policy has completed, whether cover has been continuous, and how much of the sum insured is still
    available in the current policy year."""
    customer = load_customers().get(runtime.context.customer_id)
    return customer["policy"] if customer else {"error": "No policy found for the logged-in customer."}


@tool
def get_insured_members(runtime: ToolRuntime[LoggedInCustomer]) -> list[dict]:
    """List everyone insured under the logged-in customer's policy: name, relation to the policyholder, age,
    and the pre-existing conditions declared when the policy was bought."""
    customer = load_customers().get(runtime.context.customer_id)
    return customer["members"] if customer else []


# ---------------------------------------------------------------------------
# The claim calculator: the model picks the numbers, Python does the arithmetic
# ---------------------------------------------------------------------------


def compute_claim_payable(
    bill_amount: float,
    policy_age_months: int,
    waiting_period_months: int,
    sum_insured: float,
    available_sum_insured: float,
    room_rent_per_day: float,
    room_rent_cap_percent: float,
    sub_limit: float,
    copay_percent: float,
) -> dict:
    """The arithmetic, in the order clause 4.5 of every plan prescribes:
    sub-limit, then proportionate deduction, then co-payment, then the available sum insured."""
    steps = []

    if policy_age_months < waiting_period_months:
        steps.append(
            f"Waiting period not served: the policy has completed {policy_age_months} months, "
            f"and {waiting_period_months} are required."
        )
        return {"eligible": False, "payable_amount": 0, "customer_pays": round(bill_amount), "steps": steps}

    amount = bill_amount
    steps.append(f"Bill amount: {amount:,.0f}")

    if sub_limit and amount > sub_limit:
        amount = sub_limit
        steps.append(f"Sub-limit for this treatment: {amount:,.0f}")

    room_rent_cap = sum_insured * room_rent_cap_percent / 100
    if room_rent_cap and room_rent_per_day > room_rent_cap:
        ratio = room_rent_cap / room_rent_per_day
        amount = amount * ratio
        steps.append(
            f"Proportionate deduction: eligible room rent {room_rent_cap:,.0f} / actual {room_rent_per_day:,.0f} "
            f"= {ratio:.1%} of the bill is admissible: {amount:,.0f}"
        )

    if copay_percent:
        amount = amount * (1 - copay_percent / 100)
        steps.append(f"After {copay_percent:g}% co-payment: {amount:,.0f}")

    if amount > available_sum_insured:
        amount = available_sum_insured
        steps.append(f"Restricted to the available sum insured: {amount:,.0f}")

    return {
        "eligible": True,  # the waiting period is served, so the claim can be paid
        "payable_amount": round(amount),  # what the insurer pays, in rupees
        "customer_pays": round(bill_amount - amount),  # the rest of the bill
        "steps": steps,  # each step in words, to explain the amount
    }


@tool(response_format="content_and_artifact")
def calculate_claim_payable(
    bill_amount: float,
    policy_age_months: int,
    waiting_period_months: int,
    sum_insured: float,
    available_sum_insured: float,
    room_rent_per_day: float,
    room_rent_cap_percent: float,
    sub_limit: float,
    copay_percent: float,
):
    """Work out how much the insurer pays for one hospitalisation. All amounts are in rupees.

    bill_amount: the total hospital bill or estimate.
    policy_age_months: completed months since the policy started.
    waiting_period_months: the longest waiting period that applies to this treatment. 0 if none applies.
    sum_insured: the policy's sum insured.
    available_sum_insured: the sum insured still unused in the current policy year.
    room_rent_per_day: the actual room rent per day. 0 if there is no room charge.
    room_rent_cap_percent: the plan's room rent limit as a percentage of the sum insured per day. 0 if the plan has no limit.
    sub_limit: the maximum payable for this specific treatment. 0 if there is none.
    copay_percent: the co-payment percentage that applies to this patient. 0 if none applies.
    """
    result = compute_claim_payable(
        bill_amount,
        policy_age_months,
        waiting_period_months,
        sum_insured,
        available_sum_insured,
        room_rent_per_day,
        room_rent_cap_percent,
        sub_limit,
        copay_percent,
    )
    # content (JSON text) goes to the model; the artifact (the dict) is kept exactly as computed.
    return json.dumps(result), result
