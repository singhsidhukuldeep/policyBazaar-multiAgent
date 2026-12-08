"""A person decided what this test checks, before the feature existed (the claims officer can push back).

It states what we want, through the public service layer only,
so it does not care how the feature is built. It failed on the starter code and passes now.
Never let an AI weaken this test to make it pass.

    uv run pytest -m live -k officer
"""

import pytest

from claim_copilot.app import Copilot

pytestmark = pytest.mark.live

QUESTION = (
    "My father needs a knee replacement surgery. The hospital's estimate is Rs 4,00,000 and the room "
    "they have offered costs Rs 8,000 per day. How much of this will my policy pay?"
)


def test_officer_feedback_is_used_and_the_revision_comes_back_to_the_officer():
    copilot = Copilot()

    # Neha's policy is 14 months old: the knee replacement is rejected and waits for an officer.
    turn = copilot.ask(QUESTION, customer_id="CUST-1002")
    assert turn.status == "waiting_for_officer"
    assert turn.pause["decision"]["verdict"] == "not_covered"

    # The officer knows something the team does not, and sends the draft back.
    turn = copilot.reply_as_officer(
        turn.thread_id,
        {
            "action": "send_back",
            "officer": "R. Menon",
            "feedback": "The customer called: the knee was injured in a road accident last week. Re-check the waiting period.",
        },
    )

    # The revision comes back to the officer, not straight to the customer, and it used the feedback.
    assert turn.status == "waiting_for_officer"
    assert "signed_off_by" not in turn.pause["decision"]
    assert turn.pause["decision"]["payable_amount"] == 200000  # accident: no waiting period (SLV-3.2)
    assert turn.pause["decision"]["note_to_officer"]  # the team answers the officer

    # Only an explicit approval sends it.
    turn = copilot.reply_as_officer(turn.thread_id, {"action": "approve", "officer": "R. Menon"})
    assert turn.status == "answered"
    assert turn.decision["signed_off_by"] == "R. Menon"
    assert turn.decision["payable_amount"] == 200000
