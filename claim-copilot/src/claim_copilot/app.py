"""The service layer: the one place the outside world talks to the copilot.

The CLI uses it today; a web UI or an API would use the same three calls:

    copilot = Copilot()
    turn = copilot.ask("My mother needs a knee replacement ...", customer_id="CUST-1001")
    turn = copilot.reply_as_customer(turn.thread_id, "It is a hernia surgery, Rs 90,000")
    turn = copilot.reply_as_officer(turn.thread_id, {"action": "approve", "officer": "R. Menon"})

Each call returns a `Turn`: either the team's answer, or what the paused graph is waiting for.
"""

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any, Literal
from uuid import uuid4

from langchain_core.messages import BaseMessage, HumanMessage
from langgraph.types import Command
from langsmith import trace

from claim_copilot import feedback, guards
from claim_copilot.config import MODEL
from claim_copilot.graph import build_copilot
from claim_copilot.humans import parse_officer_reply

Status = Literal["answered", "waiting_for_customer", "waiting_for_officer", "blocked"]
OnMessage = Callable[[str, BaseMessage], None]  # called with (node name, message) as each message is produced


@dataclass
class Turn:
    """What one call to the copilot produced."""

    thread_id: str  # the conversation; pass it back to continue it
    status: Status
    decision: dict | None  # the team's latest structured decision (see writer.ClaimDecision)
    pause: dict | None = None  # what the paused graph is asking, when status is waiting_for_*
    run_id: str | None = None  # the trace id we chose for the latest call on this thread in this process; feedback attaches to it
    guard_notes: list[str] = field(
        default_factory=list
    )  # what the guardrails did to this call's input and to what the customer reads
    refusal: str | None = None  # when status is blocked: what to tell the customer. The graph did not run.


class Copilot:
    def __init__(self):
        self.graph = build_copilot()  # in-memory checkpointer: conversations live as long as this object
        self._last_run: dict[str, str] = {}  # thread_id -> run_id of the latest call, kept for feedback

    # ------------------------------------------------------------------ public calls

    def ask(self, question: str, customer_id: str, thread_id: str | None = None, on_message: OnMessage | None = None) -> Turn:
        """A customer's question. Pass an earlier thread_id to ask a follow-up in the same conversation.

        The message is checked first: personal data is redacted before anything else sees it, and a message that is
        refused comes back as status "blocked" without running the graph."""
        thread_id = thread_id or str(uuid4())
        guard = guards.check_input(question)
        if not guard.allowed:
            return self._blocked(thread_id, guard)
        inputs = {"messages": [HumanMessage(guard.text)], "customer_id": customer_id}
        return self._run(inputs, thread_id, "claim question", customer_id, on_message, guard.notes, {"question": guard.text})

    def reply_as_customer(self, thread_id: str, text: str, on_message: OnMessage | None = None) -> Turn:
        """The customer's answer to a question the team asked them. Checked like a question; if it is refused the
        conversation stays waiting for the customer."""
        self._expect_pause(thread_id, "customer")
        guard = guards.check_input(text)
        if not guard.allowed:
            return self._blocked(thread_id, guard)
        return self._run(
            Command(resume=guard.text),
            thread_id,
            "customer reply",
            self._customer_of(thread_id),
            on_message,
            guard.notes,
            {"reply": guard.text},
        )

    def reply_as_officer(self, thread_id: str, reply: Any, on_message: OnMessage | None = None) -> Turn:
        """A claims officer's reply: {"action": "approve" | "edit" | "send_back", "officer": NAME, "answer": ..., "feedback": ...}.

        An invalid reply raises ValueError and leaves the conversation waiting for the officer."""
        self._expect_pause(thread_id, "claims officer")
        checked = parse_officer_reply(reply)
        feedback.officer_action(self._last_run.get(thread_id), checked.model_dump())  # on the run that made the draft
        return self._run(
            Command(resume=checked.model_dump()),
            thread_id,
            "officer review",
            self._customer_of(thread_id),
            on_message,
            [],
            {"officer_reply": checked.model_dump()},
        )

    def give_feedback(self, run_id: str | None, helpful: bool, comment: str | None = None) -> None:
        """The customer's rating of an answer, recorded in LangSmith on the run that produced it (`turn.run_id`).

        Does nothing when tracing is off and never raises: a LangSmith problem only logs a warning."""
        feedback.customer_helpful(
            run_id, helpful, guards.redact_comment(comment)
        )  # a free-text field: no phone numbers in traces

    def current_turn(self, thread_id: str) -> Turn:
        """Where a conversation stands right now, without running anything. What the customer reads is guarded."""
        return self._present(self._raw_turn(thread_id))

    # ------------------------------------------------------------------ internals

    def _raw_turn(self, thread_id: str) -> Turn:
        """The conversation as the graph has it, unguarded (internal: no moderation call, no rewriting)."""
        snapshot = self.graph.get_state(self._config(thread_id))
        run_id = self._last_run.get(thread_id)
        decision = snapshot.values.get("decision")
        if snapshot.interrupts:
            pause = snapshot.interrupts[0].value
            status = "waiting_for_customer" if pause.get("waiting_for") == "customer" else "waiting_for_officer"
            return Turn(thread_id, status, decision, pause, run_id)
        return Turn(thread_id, "answered", decision, run_id=run_id)

    @staticmethod
    def _config(thread_id: str) -> dict:
        return {"configurable": {"thread_id": thread_id}}

    def _customer_of(self, thread_id: str) -> str | None:
        return self.graph.get_state(self._config(thread_id)).values.get("customer_id")

    def _expect_pause(self, thread_id: str, waiting_for: str) -> None:
        pause = self._raw_turn(thread_id).pause
        if not pause or pause.get("waiting_for") != waiting_for:
            raise ValueError(f"Thread {thread_id} is not waiting for the {waiting_for}.")

    def _blocked(self, thread_id: str, guard: guards.GuardResult) -> Turn:
        """A refused message: nothing ran, nothing was stored, and a conversation that was waiting still is."""
        return Turn(thread_id, "blocked", None, guard_notes=guard.notes, refusal=guard.text)

    def _present(self, turn: Turn) -> Turn:
        """Check everything the customer reads: the released answer and the question the team asks them.

        The officer's draft is not customer-facing, so it is left alone. Only the returned Turn changes; the
        conversation itself keeps what the team wrote."""
        if turn.status == "answered" and turn.decision:
            claim_answer = turn.decision.get("verdict") in ("covered", "partially_covered")
            guard = guards.check_output(turn.decision["answer"], claim_answer)
            return replace(turn, decision={**turn.decision, "answer": guard.text}, guard_notes=[*turn.guard_notes, *guard.notes])
        if turn.status == "waiting_for_customer" and turn.pause:
            guard = guards.check_output(turn.pause.get("question", ""))
            return replace(turn, pause={**turn.pause, "question": guard.text}, guard_notes=[*turn.guard_notes, *guard.notes])
        return turn

    def _run(
        self,
        inputs,
        thread_id: str,
        name: str,
        customer_id: str | None,
        on_message: OnMessage | None,
        input_notes: list[str],
        shown_input: dict,
    ) -> Turn:
        """Run the graph inside a LangSmith run of our own, so the guards' notes are set before that run ends.

        LangSmith refuses a second update to a finished run, so the output guard has to finish first. We pick the run
        id ourselves so it is known before the run starts and works with tracing off (then nothing is sent)."""
        run_id = uuid4()
        self._last_run[thread_id] = str(run_id)
        metadata = {"customer_id": customer_id, "thread_id": thread_id}
        with trace(
            name,
            run_id=run_id,
            tags=["claim-copilot", MODEL],
            metadata={**metadata, "guard_notes": input_notes},
            inputs=shown_input,  # the redacted text, never what the customer typed
        ) as run:
            for update in self.graph.stream(inputs, {**self._config(thread_id), "metadata": metadata}, stream_mode="updates"):
                for node, change in update.items():
                    if node == "__interrupt__" or not isinstance(change, dict):
                        continue
                    for message in change.get("messages", []):
                        if on_message:
                            on_message(node, message)
            turn = self._present(replace(self._raw_turn(thread_id), guard_notes=list(input_notes)))
            run.add_metadata({"guard_notes": turn.guard_notes})
            run.add_outputs({"status": turn.status, "decision": turn.decision, "pause": turn.pause})  # what the customer reads
        return turn
