"""The service layer: the one place the outside world talks to the copilot.

The CLI uses it today; a web UI or an API would use the same three calls:

    copilot = Copilot()
    turn = copilot.ask("My mother needs a knee replacement ...", customer_id="CUST-1001")
    turn = copilot.reply_as_customer(turn.thread_id, "It is a hernia surgery, Rs 90,000")
    turn = copilot.reply_as_officer(turn.thread_id, "R. Menon")

Each call returns a `Turn`: either the team's answer, or what the paused graph is waiting for.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal
from uuid import uuid4

from langchain_core.messages import BaseMessage, HumanMessage
from langgraph.types import Command

from claim_copilot.graph import build_copilot

Status = Literal["answered", "waiting_for_customer", "waiting_for_officer"]
OnMessage = Callable[[str, BaseMessage], None]  # called with (node name, message) as each message is produced


@dataclass
class Turn:
    """What one call to the copilot produced."""

    thread_id: str  # the conversation; pass it back to continue it
    status: Status
    decision: dict | None  # the team's latest structured decision (see writer.ClaimDecision)
    pause: dict | None = None  # what the paused graph is asking, when status is waiting_for_*


class Copilot:
    def __init__(self):
        self.graph = build_copilot()  # in-memory checkpointer: conversations live as long as this object

    # ------------------------------------------------------------------ public calls

    def ask(self, question: str, customer_id: str, thread_id: str | None = None, on_message: OnMessage | None = None) -> Turn:
        """A customer's question. Pass an earlier thread_id to ask a follow-up in the same conversation."""
        thread_id = thread_id or str(uuid4())
        inputs = {"messages": [HumanMessage(question)], "customer_id": customer_id}
        return self._run(inputs, thread_id, on_message)

    def reply_as_customer(self, thread_id: str, text: str, on_message: OnMessage | None = None) -> Turn:
        """The customer's answer to a question the team asked them."""
        self._expect_pause(thread_id, "customer")
        return self._run(Command(resume=text), thread_id, on_message)

    def reply_as_officer(self, thread_id: str, reply: Any, on_message: OnMessage | None = None) -> Turn:
        """A claims officer's reply to a sign-off request: their name, or a dict such as {"officer": "R. Menon"}."""
        self._expect_pause(thread_id, "claims officer")
        return self._run(Command(resume=reply), thread_id, on_message)

    def current_turn(self, thread_id: str) -> Turn:
        """Where a conversation stands right now, without running anything."""
        snapshot = self.graph.get_state(self._config(thread_id))
        decision = snapshot.values.get("decision")
        if snapshot.interrupts:
            pause = snapshot.interrupts[0].value
            status = "waiting_for_customer" if pause.get("waiting_for") == "customer" else "waiting_for_officer"
            return Turn(thread_id, status, decision, pause)
        return Turn(thread_id, "answered", decision)

    # ------------------------------------------------------------------ internals

    @staticmethod
    def _config(thread_id: str) -> dict:
        return {"configurable": {"thread_id": thread_id}}

    def _expect_pause(self, thread_id: str, waiting_for: str) -> None:
        pause = self.current_turn(thread_id).pause
        if not pause or pause.get("waiting_for") != waiting_for:
            raise ValueError(f"Thread {thread_id} is not waiting for the {waiting_for}.")

    def _run(self, inputs, thread_id: str, on_message: OnMessage | None) -> Turn:
        for update in self.graph.stream(inputs, self._config(thread_id), stream_mode="updates"):
            for node, change in update.items():
                if node == "__interrupt__" or not isinstance(change, dict):
                    continue
                for message in change.get("messages", []):
                    if on_message:
                        on_message(node, message)
        return self.current_turn(thread_id)
