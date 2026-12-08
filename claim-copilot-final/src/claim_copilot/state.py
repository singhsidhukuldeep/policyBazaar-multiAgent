"""The shared state that travels through the graph.

`messages` is the team conversation: one list everyone reads and adds to, like a group chat.
Next to it we keep a few facts in structured form, because code checks them later.

Keys with a reducer are combined with what is already there (`messages` appends,
`retrieved_clauses` joins lists). Keys without one are simply overwritten.
"""

import operator
from typing import Annotated

from langgraph.graph import MessagesState
from langgraph.managed.is_last_step import RemainingSteps


class ClaimState(MessagesState):  # brings `messages`, the team conversation
    customer_id: str  # who is asking; a real app takes it from the login
    retrieved_clauses: Annotated[list[str], operator.add]  # every clause ID the policy search returned
    estimate: dict | None  # the calculator's exact output; None means the estimator did not calculate
    decision: dict  # the team's answer, in structured form (see writer.ClaimDecision)
    review_issues: list[str]  # what the compliance reviewer objected to
    revisions: int  # how many times a draft was sent back by the compliance reviewer
    officer_notes: Annotated[list[dict], operator.add]  # every claims officer action on this thread, oldest first
    officer_sent_back: bool  # True from an officer's send-back until they sign off: the revision must return to them
    remaining_steps: RemainingSteps  # filled in by LangGraph: steps left in this run (read only)
