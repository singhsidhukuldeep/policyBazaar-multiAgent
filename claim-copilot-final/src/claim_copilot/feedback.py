"""Feedback, stored in LangSmith on the run it is about.

LangSmith calls any score on a run "feedback". We record three kinds:

    key               from               value
    ----------------  -----------------  ----------------------------------------------------
    customer_helpful  the customer       score 1 (helpful) or 0 (not helpful), optional comment
    officer_action    a claims officer   value approve / edit / send_back; comment = their feedback
    output_guard      our guardrails     value "changed"; comment = what the output guard fixed

Feedback attaches to a traced run, so with tracing off these calls do nothing. It is a side channel:
it is queued and sent in the background (never making a person wait), and a failure is logged,
never raised.
"""

import logging
from functools import lru_cache

from langsmith import Client
from langsmith.address import address_from_env

from claim_copilot.config import tracing_enabled

log = logging.getLogger(__name__)


@lru_cache
def _client() -> Client:
    return Client()


def record(run_id: str | None, key: str, *, score: float | None = None, value=None, comment: str | None = None) -> bool:
    """Attach one piece of feedback to a run. Returns True if it was queued."""
    if not run_id or not tracing_enabled():
        return False
    try:
        _client().create_feedback(
            run_id,
            trace_id=run_id,  # our runs are roots of their own trace; with trace_id, LangSmith batches it in the background
            key=key,
            score=score,
            value=value,
            comment=comment,
            address=address_from_env(),  # the agent the runs were traced to (LANGSMITH_AGENT_ID / _ENVIRONMENT)
        )
        return True
    except Exception as error:  # feedback is a side channel: never let it break a conversation
        log.warning("Could not record %s feedback on run %s: %s", key, run_id, error)
        return False


def record_customer_feedback(run_id: str | None, helpful: bool, comment: str | None = None) -> bool:
    return record(run_id, "customer_helpful", score=1 if helpful else 0, comment=(comment or "").strip() or None)


def record_officer_action(run_id: str | None, action: str, feedback: str | None = None) -> bool:
    return record(run_id, "officer_action", value=action, comment=(feedback or "").strip() or None)


def record_output_guard(run_id: str | None, notes: list[str]) -> bool:
    return record(run_id, "output_guard", value="changed", comment="; ".join(notes))
