"""note_to_officer is private, and the chat window survives an officer's invalid reply."""

from types import SimpleNamespace

from claim_copilot import cli, writer
from claim_copilot.app import Turn
from claim_copilot.humans import parse_officer_reply
from claim_copilot.writer import ClaimDecision

NOTE = "Waiting period waived because of the accident."
DRAFT = {"verdict": "not_covered", "payable_amount": 0, "cited_clauses": [], "answer": "..."}


class FakeWriter:
    """Stands in for the model: always writes a note, as a model might even when it should not."""

    def invoke(self, messages):
        return ClaimDecision(
            verdict="partially_covered", payable_amount=200000, cited_clauses=[], answer="...", note_to_officer=NOTE
        )


def written_decision(monkeypatch, **state):
    monkeypatch.setattr(writer, "_writer_llm", lambda: FakeWriter())
    return writer.decision_writer({"messages": [], **state})["decision"]


def test_the_writer_keeps_the_note_while_a_send_back_is_pending(monkeypatch):
    assert written_decision(monkeypatch, officer_feedback="road accident")["note_to_officer"] == NOTE


def test_the_writer_drops_a_note_nobody_asked_for(monkeypatch):
    assert written_decision(monkeypatch)["note_to_officer"] == ""  # no send-back, so no note, e.g. on a later question
    assert written_decision(monkeypatch, officer_feedback=None)["note_to_officer"] == ""


def test_the_chat_window_asks_the_officer_again_after_an_invalid_reply(monkeypatch, capsys):
    """An empty feedback is invalid: the chat says so, stays paused, signs nothing off, and the next valid reply works."""
    replies = []

    class FakeCopilot:
        def ask(self, text, customer_id, thread_id=None, on_message=None):
            pause = {"waiting_for": "claims officer", "reason": "r", "decision": DRAFT, "open_issues": []}
            return Turn("t1", "waiting_for_officer", DRAFT, pause)

        def reply_as_officer(self, thread_id, reply, on_message=None):
            replies.append(reply)
            parse_officer_reply(reply)  # raises ValueError for an invalid reply, as the real one does
            return Turn("t1", "answered", {**DRAFT, "signed_off_by": reply["officer"]})

    typed = iter(
        ["My claim?", "send_back", "R. Menon", "", "approve", "R. Menon", "", "/quit"]
    )  # the empty feedback is invalid; "" skips the helpful rating
    monkeypatch.setattr(cli, "Copilot", FakeCopilot)
    monkeypatch.setattr("builtins.input", lambda prompt="": next(typed))

    assert cli.cmd_chat(SimpleNamespace(customer="CUST-1002")) == 0

    assert [r["action"] for r in replies] == ["send_back", "approve"]
    out = capsys.readouterr().out
    assert "Not accepted, nothing was signed off" in out
    assert "Signed off by : R. Menon" in out
