"""The full copilot graph: who runs after whom.

                   +--------------+
question  -------> |  supervisor  | <----------------+--------------------+
                   +------+-------+                  | report back        | the customer's reply
        +-----------------+-----------------+        |                    |
        v                 v                 v        |                    |
 customer_agent     policy_expert    claim_estimator                      |
                          |                                               |
                          v  when the team has what it needs              |
                   decision_writer ----- a detail is missing ----> ask_customer  (pause)
                     ^         |
              revise |         v
                 compliance_reviewer
                          |  a rejection, or issues that will not go away
                          v
                    human_review  (pause)  --->  final decision   (approve, edit)
                          |
                          +--- send back with feedback ---> claim_estimator, and the revised draft returns here
"""

from typing import Literal

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from claim_copilot.compliance import compliance_reviewer
from claim_copilot.config import RECURSION_LIMIT
from claim_copilot.humans import ask_customer, human_review
from claim_copilot.specialists import call_claim_estimator, call_customer_agent, call_policy_expert
from claim_copilot.state import ClaimState
from claim_copilot.supervisor import supervisor
from claim_copilot.writer import decision_writer

MAX_REVISIONS = 2  # the writer may rewrite a draft this many times before a claims officer takes over


def after_draft(state: ClaimState) -> Literal["ask_customer", "compliance_reviewer"]:
    """A question for the customer goes to ask_customer; every other draft goes to compliance."""
    return "ask_customer" if state["decision"]["verdict"] == "need_more_info" else "compliance_reviewer"


def after_review(state: ClaimState) -> Literal["decision_writer", "human_review", "__end__"]:
    """Send the draft back to the writer (at most MAX_REVISIONS times), to a claims officer, or finish."""
    if state["review_issues"]:
        return "decision_writer" if state["revisions"] <= MAX_REVISIONS else "human_review"
    if state["decision"]["verdict"] == "not_covered" or state.get("officer_feedback"):
        return "human_review"  # every rejection needs a person's sign-off, and so does a draft the officer sent back
    return END


def build_graph() -> StateGraph:
    """The wiring, not yet compiled."""
    builder = StateGraph(ClaimState)

    builder.add_node("supervisor", supervisor)  # decides who works next
    builder.add_node("customer_agent", call_customer_agent)  # looks up the customer's policy record
    builder.add_node("policy_expert", call_policy_expert)  # finds the clauses that apply
    builder.add_node("claim_estimator", call_claim_estimator)  # works out the payable amount
    builder.add_node("decision_writer", decision_writer)  # drafts the decision for the customer
    builder.add_node("compliance_reviewer", compliance_reviewer)  # checks the draft
    builder.add_node("ask_customer", ask_customer)  # pauses until the customer replies
    builder.add_node("human_review", human_review)  # pauses until a claims officer replies

    builder.add_edge(START, "supervisor")
    # No edges leave the supervisor here: its Command picks a specialist or the decision writer.
    builder.add_edge("customer_agent", "supervisor")  # each specialist reports back
    builder.add_edge("policy_expert", "supervisor")
    builder.add_edge("claim_estimator", "supervisor")
    builder.add_conditional_edges("decision_writer", after_draft)
    builder.add_conditional_edges("compliance_reviewer", after_review)
    builder.add_edge("ask_customer", "supervisor")  # with the reply in hand, the team carries on
    # No edge leaves human_review here: its Command ends the run (approve, edit) or sends the draft back to the estimator.
    return builder


def build_copilot(checkpointer=None):
    """Compile the graph. The checkpointer saves state after every step, so a paused run can resume."""
    return build_graph().compile(checkpointer=checkpointer or InMemorySaver()).with_config(recursion_limit=RECURSION_LIMIT)
