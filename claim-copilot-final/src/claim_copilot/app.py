"""The service layer: the one place the outside world talks to the copilot.

The CLI and the web UI both use these calls:

    copilot = Copilot()
    turn = copilot.ask("My mother needs a knee replacement ...", customer_id="CUST-1001")
    turn = copilot.reply_as_customer(turn.thread_id, "It is a hernia surgery, Rs 90,000")
    turn = copilot.reply_as_officer(turn.thread_id, {"action": "send_back", "officer": "R. Menon", "feedback": "..."})
    copilot.give_feedback(turn.run_id, helpful=True, comment="Clear answer")

Each call returns a `Turn`: the team's answer, what the paused graph is waiting for, or a refusal.

Around the graph, this layer adds:
- guardrails: every customer message goes through guards.check_input before the team sees it, and every
  text a customer will read goes through guards.check_output (an officer previews exactly that text);
- tracing: each run gets a name, tags, metadata and a run ID, so it can be found in LangSmith;
- feedback: customer ratings and officer actions are recorded on the run they are about.
"""

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Literal
from uuid import uuid4

from langchain_core.messages import BaseMessage, HumanMessage
from langgraph.types import Command

from claim_copilot.config import MODEL
from claim_copilot.feedback import record_customer_feedback, record_officer_action, record_output_guard
from claim_copilot.graph import build_copilot
from claim_copilot.guards import GuardResult, check_input, check_output
from claim_copilot.humans import OfficerReply

Status = Literal["answered", "waiting_for_customer", "waiting_for_officer", "blocked"]
OnMessage = Callable[[str, BaseMessage], None]  # called with (node name, message) as each message is produced
OFFICER_ONLY_FIELDS = ("note_to_officer",)  # never part of what a customer receives


@dataclass
class Turn:
    """What one call to the copilot produced."""

    thread_id: str  # the conversation; pass it back to continue it
    status: Status  # "blocked": a guardrail stopped a message; `decision.answer` holds the refusal
    decision: dict | None  # the team's latest structured decision (see writer.ClaimDecision)
    pause: dict | None = None  # what the paused graph is asking, when it is waiting for someone
    run_id: str | None = None  # the LangSmith run behind this turn: feedback attaches to it
    guard_notes: list[str] = field(default_factory=list)  # what the guardrails did, in plain words


class Copilot:
    def __init__(self):
        self.graph = build_copilot()  # in-memory checkpointer: conversations live as long as this object
        self._last_run_id: dict[str, str] = {}  # thread ID -> the run that produced its latest draft

    # ------------------------------------------------------------------ public calls

    def ask(self, question: str, customer_id: str, thread_id: str | None = None, on_message: OnMessage | None = None) -> Turn:
        """A customer's question. Pass an earlier thread_id to ask a follow-up in the same conversation.

        Raises ValueError if that conversation is waiting for someone (a new question would silently drop
        the pending review), or belongs to another customer.
        """
        if thread_id:
            self._expect_open_thread(thread_id, customer_id)
        thread_id = thread_id or str(uuid4())
        guard = check_input(question)
        if not guard.allowed:
            return self._blocked(thread_id, guard)
        inputs = {"messages": [HumanMessage(guard.text)], "customer_id": customer_id}
        return self._run(inputs, thread_id, "claim question", customer_id, guard.notes, on_message)

    def reply_as_customer(self, thread_id: str, text: str, on_message: OnMessage | None = None) -> Turn:
        """The customer's answer to a question the team asked them. A blocked reply leaves the question open."""
        self._expect_pause(thread_id, "customer")
        guard = check_input(text)
        if not guard.allowed:
            return self._blocked(thread_id, guard)
        return self._run(
            Command(resume=guard.text), thread_id, "customer reply", self._customer_of(thread_id), guard.notes, on_message
        )

    def reply_as_officer(self, thread_id: str, reply: OfficerReply | dict, on_message: OnMessage | None = None) -> Turn:
        """A claims officer's review: approve, edit, or send back with feedback (see humans.OfficerReply).

        Raises pydantic.ValidationError for anything that is not one complete, unambiguous action, so an
        unclear reply can never be mistaken for an approval. Who may call this is the caller's job to check:
        this layer trusts that the caller is an authenticated claims officer.
        """
        reply = OfficerReply.model_validate(reply)
        self._expect_pause(thread_id, "claims officer")
        record_officer_action(self._last_run_id.get(thread_id), reply.action, reply.feedback)
        resume = Command(resume=reply.model_dump())
        return self._run(resume, thread_id, "officer review", self._customer_of(thread_id), [], on_message)

    def give_feedback(self, run_id: str | None, helpful: bool, comment: str | None = None) -> bool:
        """The customer's rating of an answer (pass that turn's run_id). True if it was queued for LangSmith."""
        return record_customer_feedback(run_id, helpful, comment)

    def current_turn(self, thread_id: str) -> Turn:
        """Where a conversation stands, as the graph holds it: the team's own text, before any output guardrail."""
        snapshot = self.graph.get_state({"configurable": {"thread_id": thread_id}})
        decision = snapshot.values.get("decision")
        if snapshot.interrupts:
            pause = snapshot.interrupts[0].value
            status = "waiting_for_customer" if pause.get("waiting_for") == "customer" else "waiting_for_officer"
            return Turn(thread_id, status, decision, pause)
        return Turn(thread_id, "answered", decision)

    # ------------------------------------------------------------------ internals

    @staticmethod
    def _config(thread_id: str, run_id: str, run_name: str, customer_id: str | None, guard_notes: list[str]) -> dict:
        """Everything LangSmith needs to file this run where we can find it again."""
        return {
            "configurable": {"thread_id": thread_id},  # the checkpointer's conversation, and LangSmith's thread
            "run_id": run_id,  # chosen by us, so feedback can be attached to this run later
            "run_name": run_name,  # the trace's title: claim question / customer reply / officer review
            "tags": ["claim-copilot", MODEL],
            "metadata": {"customer_id": customer_id, "thread_id": thread_id, "input_guard": guard_notes},
        }

    def _customer_of(self, thread_id: str) -> str | None:
        return self.graph.get_state({"configurable": {"thread_id": thread_id}}).values.get("customer_id")

    def _expect_pause(self, thread_id: str, waiting_for: str) -> None:
        pause = self.current_turn(thread_id).pause
        if not pause or pause.get("waiting_for") != waiting_for:
            raise ValueError(f"Thread {thread_id} is not waiting for the {waiting_for}.")

    def _expect_open_thread(self, thread_id: str, customer_id: str) -> None:
        current = self.current_turn(thread_id)
        if current.pause:
            raise ValueError(f"Thread {thread_id} is waiting for the {current.pause['waiting_for']}; answer that first.")
        owner = self._customer_of(thread_id)
        if owner and owner != customer_id:
            raise ValueError(f"Thread {thread_id} belongs to another customer.")

    def _blocked(self, thread_id: str, guard: GuardResult) -> Turn:
        """A guardrail refused a message: the team never sees it, and any open question stays open."""
        refusal = {"verdict": "cannot_answer", "payable_amount": 0, "cited_clauses": [], "answer": guard.text}
        still_open = self._customer_view(self.current_turn(thread_id))  # e.g. the team's question, guarded
        pause = still_open.pause if still_open.status in ("waiting_for_customer", "waiting_for_officer") else None
        return Turn(thread_id, "blocked", refusal, pause, guard_notes=guard.notes + still_open.guard_notes)

    def _run(self, inputs, thread_id: str, run_name: str, customer_id: str | None, guard_notes: list[str], on_message) -> Turn:
        run_id = str(uuid4())
        config = self._config(thread_id, run_id, run_name, customer_id, guard_notes)
        for update in self.graph.stream(inputs, config, stream_mode="updates"):
            for node, change in update.items():
                if node == "__interrupt__" or not isinstance(change, dict):
                    continue
                for message in change.get("messages", []):
                    if on_message:
                        on_message(node, message)
        self._last_run_id[thread_id] = run_id

        turn = self._customer_view(replace(self.current_turn(thread_id), run_id=run_id, guard_notes=list(guard_notes)))
        output_notes = turn.guard_notes[len(guard_notes) :]
        if any(note.startswith(("fixed", "redacted", "answer withheld")) for note in output_notes):
            record_output_guard(run_id, output_notes)  # what the customer saw differs from what the team wrote
        return turn

    def _customer_view(self, turn: Turn) -> Turn:
        """Put whatever a customer will read through the output guard.

        answered              the answer (officer-only fields removed); if moderation withholds it, a refusal
        waiting_for_customer  the team's question to the customer
        waiting_for_officer   the draft's answer, so the officer approves exactly what the customer will read
        """
        if turn.status == "answered" and turn.decision:
            result = check_output(turn.decision["answer"], turn.decision["verdict"])
            decision = {k: v for k, v in turn.decision.items() if k not in OFFICER_ONLY_FIELDS}
            if not result.allowed:
                decision = {"verdict": "cannot_answer", "payable_amount": 0, "cited_clauses": [], "answer": result.text}
                return replace(turn, status="blocked", decision=decision, guard_notes=turn.guard_notes + result.notes)
            return replace(turn, decision={**decision, "answer": result.text}, guard_notes=turn.guard_notes + result.notes)
        if turn.status == "waiting_for_customer":
            result = check_output(turn.pause["question"], "need_more_info")
            return replace(turn, pause={**turn.pause, "question": result.text}, guard_notes=turn.guard_notes + result.notes)
        if turn.status == "waiting_for_officer":
            draft = turn.pause["decision"]
            result = check_output(draft["answer"], draft["verdict"])
            preview = {**draft, "answer": result.text}
            return replace(turn, pause={**turn.pause, "decision": preview, "preview_notes": result.notes})
        return turn


def officer_reply(action: str, officer: str, text: str | None = None) -> dict:
    """Build an officer reply from a form: the text is the new answer (edit) or the feedback (send back).

    Text given with an approval is passed on as feedback, so validation refuses it: an approval with an
    objection attached is ambiguous, and must never go out as an approval.
    """
    reply = {"action": action, "officer": officer}
    if text:
        reply["answer" if action == "edit" else "feedback"] = text
    return reply
