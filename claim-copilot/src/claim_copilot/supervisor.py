"""The supervisor: reads the team conversation and decides who works next.

Its reply is forced into the `Route` schema (structured output), so it is always one of
four valid choices and never free text we would have to parse.
"""

from typing import Literal

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, get_buffer_string
from langgraph.types import Command
from pydantic import BaseModel, Field

from claim_copilot.config import get_llm
from claim_copilot.state import ClaimState

SUPERVISOR_PROMPT = """You lead a small claims team at Chhatri Health Insurance. Customers ask about their health cover, and the team answers. You never answer yourself: you read the team's conversation and decide who works next.

Your team:
- customer_agent looks up this customer's policy record: plan, sum insured, policy age, insured members, their ages and declared conditions. It is needed whenever the answer depends on the customer's own policy.
- policy_expert finds the clauses of the policy wording that govern the question and reports what they say. It needs to know which plan to search, so when the question is about the customer's own policy, the customer record must be in the conversation first.
- claim_estimator decides whether a specific treatment is payable and calculates the amount. It checks waiting periods against the policy's age and applies the plan's limits. It needs both the customer record and the policy findings. Whenever the customer asks whether a particular claim will be paid, or how much they will get, the estimator must run before you finish.
- FINISH hands over to the decision writer. Choose it when the conversation holds everything needed to answer. Also choose it straight away when the question has nothing to do with health insurance cover, because no specialist can help with it.

Choose exactly one next step. Do not send the same specialist twice in a row.

Specialists cannot ask the customer anything. If a claim question leaves out the treatment or the bill amount, no specialist can fix that: choose FINISH, and the writer will ask the customer. The same applies when customer_agent has looked and reported that no policy exists for this customer. A policy record that has simply not been looked up yet is a different matter: send customer_agent for it. Do not hold a claim back for any other missing detail, such as the room type or whether an accident was involved: the estimator works on standard assumptions for those.

The conversation may hold earlier questions from the same customer. Reports written for an earlier question still count, so send a specialist again only when the latest question needs something their earlier report does not cover, for example a new estimate when the bill or the room has changed."""

NextNode = Literal["customer_agent", "policy_expert", "claim_estimator", "decision_writer"]

STEPS_KEPT_FOR_WRITING = 12  # below this many remaining steps, stop delegating and answer with what we have


class Route(BaseModel):
    reason: str = Field(description="One sentence explaining why this is the right next step.")
    next: Literal["customer_agent", "policy_expert", "claim_estimator", "FINISH"]


def _router():
    return get_llm().with_structured_output(Route)


def supervisor(state: ClaimState) -> Command[NextNode]:
    if state["remaining_steps"] < STEPS_KEPT_FOR_WRITING:  # keep enough steps for the writer and the reviewer
        route = Route(reason="We are running out of steps, so answer with what we have.", next="FINISH")
    else:
        route = _router().invoke([SystemMessage(SUPERVISOR_PROMPT), HumanMessage(get_buffer_string(state["messages"]))])
    goto = "decision_writer" if route.next == "FINISH" else route.next
    return Command(goto=goto, update={"messages": [AIMessage(f"To {goto}: {route.reason}", name="supervisor")]})
