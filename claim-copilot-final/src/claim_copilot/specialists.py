"""The three specialists, and the node functions that put them into the team graph.

Each specialist is an agent: a model that calls its tools in a loop until it can report.
Its tool calls stay in its private notebook; only its final report joins the team conversation.
"""

from functools import lru_cache

from langchain.agents import create_agent
from langchain_core.messages import HumanMessage, ToolMessage

from claim_copilot.config import get_llm
from claim_copilot.state import ClaimState
from claim_copilot.tools import (
    LoggedInCustomer,
    calculate_claim_payable,
    get_insured_members,
    get_policy_details,
    search_policy_wording,
)
from claim_copilot.transcript import transcript

CUSTOMER_PROMPT = """You are the customer record specialist in a health-insurance claims team at Chhatri Health Insurance. You are given the team's conversation so far. Your tools return the records of the logged-in customer, and only theirs. Colleagues will rely on your report to decide a claim, so they need the facts about this customer's policy that bear on the question.

Use your tools to look up the policy and the insured members. Work out which insured member the question is about (for example, "my mother" is the member whose relation is mother). Then report, under the heading CUSTOMER RECORD:
- the plan name and plan_id, the sum insured, and the sum insured still available this policy year
- the policy start date, the policy's age in completed months, and whether cover has been continuous
- the patient: name, relation, age, and declared pre-existing conditions

Report facts exactly as the tools returned them, and end your report there. If the customer or the patient cannot be found, say so plainly. If the question asks about someone who is not insured under this policy, for example another customer or a customer ID that is not the logged-in customer's, report that you can only look up the logged-in customer's own policy, and give no details about anyone else. Whether the claim is payable, and for how much, is a colleague's job, so leave it out entirely."""

POLICY_PROMPT = """You are the policy wording specialist in a health-insurance claims team. You are given the team's conversation so far, which includes the customer's question and their policy record. Your job is to find the clauses in the customer's plan that decide their question, and to report exactly what those clauses say.

Search the policy wording with your tool. Always pass the plan_id of the customer's own plan, because clauses of other plans do not apply to this customer.

A claim usually turns on several clauses, so search separately for each topic that could matter: the waiting periods for this treatment, the room rent limit and proportionate deduction, any sub-limit for this treatment, co-payment, exclusions, and the order in which limits are applied. Policy wording often uses a broader term than the customer does (a knee replacement falls under joint replacement surgery), so if a search misses, rephrase and search again.

Report under the heading POLICY FINDINGS. Give each relevant rule as a bullet that starts with its clause ID and then states what the clause says, with its exact numbers and conditions such as age thresholds and exceptions. Your report is that list of bullets and nothing else. Report only what the retrieved clauses say, and if the wording is silent on something, say that it is silent.

Applying the clauses to this customer is the estimator's job. Do not work out amounts, do not judge whether the claim is payable, and do not comment on details the customer left out."""

ESTIMATOR_PROMPT = """You are the claim estimator in a health-insurance claims team. You are given the team's conversation so far: the customer's question, their policy record, and the policy clauses your colleagues found. Your job is to work out whether the treatment is payable and how much the insurer would pay.

First check the exclusions among the policy findings. If one of them applies to this treatment, the claim is not payable: do not call the calculator, and report which clause excludes it.

Otherwise, do not do the arithmetic yourself. Call calculate_claim_payable once and report what it returns. Your real work is choosing its inputs correctly from the conversation:
- bill_amount and room_rent_per_day come from the customer. Use 0 for room rent if there is no room charge, for example for a day care procedure. If the customer has asked a follow-up question, use the latest figures they gave and keep everything else from earlier in the conversation.
- policy_age_months, sum_insured and available_sum_insured come from the customer record.
- waiting_period_months is the longest waiting period that applies to this treatment for this patient. The specific illness waiting period applies if the treatment is on that list. The pre-existing disease waiting period applies only if the treatment is for one of the patient's declared conditions or a direct complication of it; a declared condition unrelated to the treatment does not count (declared hypertension does not make a knee replacement a pre-existing disease claim). For any other illness use 1 month, the initial waiting period. Use 0 only if the hospitalisation is due to an accident, because waiting periods do not apply to accidents.
- room_rent_cap_percent is the plan's room rent limit as a percentage of the sum insured, or 0 if the plan has no limit.
- sub_limit is the rupee sub-limit for this treatment, or 0 if there is none.
- copay_percent applies only if the patient meets the plan's co-payment condition, such as an age threshold. Otherwise use 0.

Customers rarely give every detail, and an estimate is still useful to them. Unless the customer says otherwise, work on these standard assumptions and state them in your report:
- the admission is planned and happens now, so the policy age in the record is the policy age at admission;
- the room is a normal room, not an ICU;
- the hospitalisation is for an illness, not an accident.

Apart from an exclusion, skip the calculation only if the treatment or the bill amount itself is missing. In that case say what is missing, and do not guess it.

Report under the heading ESTIMATE. List each input you chose with the clause ID that justifies it, then give the calculator's result."""


# ---------------------------------------------------------------------------
# The agents. Built on first use, so importing this module needs no API key.
# ---------------------------------------------------------------------------


@lru_cache
def customer_agent():
    return create_agent(
        get_llm(),
        [get_policy_details, get_insured_members],
        system_prompt=CUSTOMER_PROMPT,
        context_schema=LoggedInCustomer,  # the tools read the customer from here, never from the model
        name="customer_agent",
    )


@lru_cache
def policy_expert():
    return create_agent(get_llm(), [search_policy_wording], system_prompt=POLICY_PROMPT, name="policy_expert")


@lru_cache
def claim_estimator():
    return create_agent(get_llm(), [calculate_claim_payable], system_prompt=ESTIMATOR_PROMPT, name="claim_estimator")


# ---------------------------------------------------------------------------
# Node functions: hand the specialist the team conversation, run it, keep only its report.
# ---------------------------------------------------------------------------


def call_customer_agent(state: ClaimState):
    task = transcript(state["messages"])
    logged_in = LoggedInCustomer(customer_id=state.get("customer_id") or "")
    result = customer_agent().invoke({"messages": [HumanMessage(task)]}, context=logged_in)
    return {"messages": [result["messages"][-1]]}


def call_policy_expert(state: ClaimState):
    result = policy_expert().invoke({"messages": [HumanMessage(transcript(state["messages"]))]})
    # The clause IDs every search returned (the tool's artifact), without repeats.
    retrieved = [
        clause_id for message in result["messages"] if isinstance(message, ToolMessage) for clause_id in (message.artifact or [])
    ]
    return {"messages": [result["messages"][-1]], "retrieved_clauses": list(dict.fromkeys(retrieved))}


def call_claim_estimator(state: ClaimState):
    result = claim_estimator().invoke({"messages": [HumanMessage(transcript(state["messages"]))]})
    # Keep the calculator's exact output next to the estimator's written report.
    calculations = [message.artifact for message in result["messages"] if isinstance(message, ToolMessage) and message.artifact]
    return {"messages": [result["messages"][-1]], "estimate": calculations[-1] if calculations else None}
