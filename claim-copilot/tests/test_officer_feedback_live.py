"""The claims officer can send a draft back to the team, and nothing reaches the customer until they approve.

The story: Neha's father's knee replacement is rejected (the policy is 14 months old, the wait is 24). The draft waits for
the claims officer. The customer then calls and says it was a road accident, so R. Menon sends the draft back with that
feedback. The team re-checks the waiting period (it does not apply to an accident) and the new draft comes back to him,
not to the customer. Only when he approves does it reach the customer.

Real model, a few cents:  uv run pytest -m live -k officer_feedback
"""

import pytest

from claim_copilot.app import Copilot

pytestmark = pytest.mark.live

QUESTION = (
    "My father needs a knee replacement surgery. The hospital's estimate is Rs 4,00,000 and the room "
    "they have offered costs Rs 8,000 per day. How much of this will my policy pay?"
)
FEEDBACK = "The customer called: the knee was injured in a road accident last week. Re-check the waiting period."


def test_officer_sends_it_back_and_only_his_approval_reaches_the_customer():
    copilot = Copilot()

    # 1. The first draft is a rejection, and it waits for the officer.
    turn = copilot.ask(QUESTION, customer_id="CUST-1002")
    assert turn.status == "waiting_for_officer"
    assert turn.pause["decision"]["verdict"] == "not_covered"
    assert turn.pause["decision"]["payable_amount"] == 0

    # 2. R. Menon sends it back with the new fact.
    turn = copilot.reply_as_officer(turn.thread_id, {"action": "send_back", "officer": "R. Menon", "feedback": FEEDBACK})

    # 3. The new draft comes back to him, not to the customer ...
    assert turn.status == "waiting_for_officer", "a sent-back draft must return to the officer, not go to the customer"
    draft = turn.pause["decision"]
    assert draft["payable_amount"] == 200000  # accident: no waiting period; room limit 62.5%, then 20% co-payment (father is 63)
    assert not draft.get("signed_off_by"), "nobody has signed this draft off yet"
    # ... with a note for him, whatever it says.
    assert isinstance(draft.get("note_to_officer"), str)
    assert draft["note_to_officer"].strip()

    # 4. Only his approval releases it to the customer.
    turn = copilot.reply_as_officer(turn.thread_id, {"action": "approve", "officer": "R. Menon"})
    assert turn.status == "answered"
    assert turn.decision["payable_amount"] == 200000
    assert turn.decision["signed_off_by"] == "R. Menon"
