"""Feedback on traced runs, sent to LangSmith.

Feedback is a side channel: it must never break or slow a conversation. With tracing off nothing happens, and
if LangSmith fails we log a warning and carry on. With `trace_id` set, the LangSmith client queues the feedback
and sends it from a background thread. The comment is never logged, because it is the customer's own words.
"""

import logging
from functools import cache

from langsmith import Client
from langsmith.address import address_from_env
from langsmith.utils import tracing_is_enabled

logger = logging.getLogger(__name__)


@cache
def _client() -> Client:
    return Client()  # created on first use, so tracing off (and the tests) never need a key


def _record(run_id: str | None, key: str, *, score=None, value=None, comment=None, source_info=None) -> None:
    if not run_id:
        return  # no trace to attach to, for example a thread this process did not run
    try:
        if not tracing_is_enabled():
            return
        _client().create_feedback(
            key=key,
            score=score,
            value=value,
            comment=comment,
            source_info=source_info,
            trace_id=run_id,
            address=address_from_env(),
        )
    except Exception as error:  # deliberately broad: feedback must never break a conversation
        logger.warning("Could not record %r feedback for run %s in LangSmith: %s", key, run_id, error)


def customer_helpful(run_id: str | None, helpful: bool, comment: str | None = None) -> None:
    """The customer's rating of an answer: score 1 (helpful) or 0, with their comment."""
    _record(run_id, "customer_helpful", score=1 if helpful else 0, comment=comment or None)


def officer_action(run_id: str | None, reply: dict) -> None:
    """What the claims officer did with the draft: approve, edit or send_back (with the feedback as the comment)."""
    _record(
        run_id,
        "officer_action",
        value=reply["action"],
        comment=reply.get("feedback") or None,
        source_info={"officer": reply["officer"]},
    )
