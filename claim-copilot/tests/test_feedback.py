"""Feedback to LangSmith, against a fake LangSmith: it is queued only when tracing is on and can never break a conversation."""

import logging
from types import SimpleNamespace

import pytest

from claim_copilot import cli, feedback
from claim_copilot.app import Copilot, Turn

ADDRESS = {"kind": "AGENT", "id": "agent-1", "environment": "prod"}
RUN = "9d654a0e-c278-4ac1-a50d-518ab1a2a544"


class FakeLangSmith:
    def __init__(self, fail: Exception | None = None):
        self.calls, self.fail = [], fail

    def create_feedback(self, **kwargs):
        if self.fail:
            raise self.fail
        self.calls.append(kwargs)


@pytest.fixture
def langsmith(monkeypatch):
    fake = FakeLangSmith()
    monkeypatch.setattr(feedback, "_client", lambda: fake)
    monkeypatch.setattr(feedback, "tracing_is_enabled", lambda: True)
    monkeypatch.setattr(feedback, "address_from_env", lambda: ADDRESS)
    return fake


def test_a_helpful_rating_is_attached_to_the_run_with_its_comment(langsmith):
    feedback.customer_helpful(RUN, True, "Clear, thanks")
    [call] = langsmith.calls
    assert call["key"] == "customer_helpful" and call["score"] == 1 and call["comment"] == "Clear, thanks"
    assert call["trace_id"] == RUN  # trace_id is what makes the SDK queue it in the background
    assert call["address"] == ADDRESS


def test_an_unhelpful_rating_scores_zero_and_the_comment_is_optional(langsmith):
    feedback.customer_helpful(RUN, False)
    assert langsmith.calls[0]["score"] == 0 and langsmith.calls[0]["comment"] is None


@pytest.mark.parametrize(
    "reply, comment",
    [
        ({"action": "approve", "officer": "R. Menon"}, None),
        ({"action": "edit", "officer": "R. Menon", "answer": "New text"}, None),
        ({"action": "send_back", "officer": "R. Menon", "feedback": "Road accident"}, "Road accident"),
    ],
)
def test_every_officer_action_is_recorded(langsmith, reply, comment):
    feedback.officer_action(RUN, reply)
    [call] = langsmith.calls
    assert call["key"] == "officer_action" and call["value"] == reply["action"] and call["comment"] == comment
    assert call["trace_id"] == RUN and call["source_info"] == {"officer": "R. Menon"}


def test_nothing_happens_when_tracing_is_off(monkeypatch, caplog):
    created = []
    monkeypatch.setattr(feedback, "_client", lambda: created.append("client"))  # an error here would be swallowed, so record it
    monkeypatch.setattr(feedback, "tracing_is_enabled", lambda: False)
    with caplog.at_level(logging.WARNING, logger="claim_copilot.feedback"):
        feedback.customer_helpful(RUN, True, "x")
        feedback.officer_action(RUN, {"action": "approve", "officer": "R. Menon"})
    assert created == [] and caplog.records == []  # no client, no call, and not even a warning


def test_nothing_happens_without_a_run_id(langsmith):
    feedback.customer_helpful(None, True)
    assert langsmith.calls == []


@pytest.mark.parametrize("broken", ["client", "address"])
def test_a_langsmith_failure_is_a_warning_and_never_leaks_the_comment(monkeypatch, caplog, langsmith, broken):
    if broken == "client":
        langsmith.fail = ConnectionError("LangSmith is down")
    else:
        monkeypatch.setattr(feedback, "address_from_env", lambda: (_ for _ in ()).throw(ValueError("bad LANGSMITH_AGENT_ID")))
    with caplog.at_level(logging.WARNING, logger="claim_copilot.feedback"):
        feedback.customer_helpful(RUN, True, "my private words")  # must not raise
    assert [r.levelname for r in caplog.records] == ["WARNING"]
    assert RUN in caplog.text and "my private words" not in caplog.text


# ---------------------------------------------------------------- the Copilot wiring


class FakeGraph:
    def __init__(self):
        self.configs = []

    def stream(self, inputs, config, stream_mode):
        self.configs.append(config)
        return []

    def get_state(self, config):
        return SimpleNamespace(values={"customer_id": "CUST-1002", "decision": None}, interrupts=[])


def offline_copilot():
    copilot = Copilot.__new__(Copilot)  # skip build_copilot: only the wiring is under test
    copilot.graph, copilot._last_run = FakeGraph(), {}
    return copilot


def test_each_run_is_named_tagged_and_carries_ids_we_chose(traces):
    """The run name, id, tags and metadata are on the LangSmith run we open around the graph (on purpose, since the
    guardrails: LangSmith refuses to update a finished run, so the guard notes need a run of our own)."""
    copilot = offline_copilot()
    turn = copilot.ask("q", customer_id="CUST-1002", thread_id="t1")
    [call] = traces.calls
    assert call.name == "claim question" and str(call.kwargs["run_id"]) == turn.run_id
    assert "claim-copilot" in call.kwargs["tags"]
    assert call.kwargs["metadata"]["customer_id"] == "CUST-1002" and call.kwargs["metadata"]["thread_id"] == "t1"
    assert call.kwargs["metadata"]["guard_notes"] == [
        "moderation skipped: no key"
    ]  # the input guard's notes are known when the run starts
    assert copilot.graph.configs[0]["metadata"] == {
        "customer_id": "CUST-1002",
        "thread_id": "t1",
    }  # and the graph's own runs carry the ids
    assert copilot.current_turn("t1").run_id == turn.run_id  # the latest run on the thread


def test_the_officer_action_goes_on_the_run_the_officer_reviewed(monkeypatch, traces):
    copilot = offline_copilot()
    copilot._last_run["t1"] = "draft-run"
    monkeypatch.setattr(copilot, "_expect_pause", lambda *a: None)
    seen = []
    monkeypatch.setattr(feedback, "officer_action", lambda run_id, reply: seen.append((run_id, reply["action"])))
    turn = copilot.reply_as_officer("t1", {"action": "approve", "officer": "R. Menon"})
    assert seen == [("draft-run", "approve")]
    assert turn.run_id != "draft-run" and traces.calls[0].name == "officer review"


def test_an_invalid_officer_reply_records_nothing(monkeypatch):
    copilot = offline_copilot()
    monkeypatch.setattr(copilot, "_expect_pause", lambda *a: None)
    monkeypatch.setattr(feedback, "officer_action", lambda *a: pytest.fail("recorded an invalid reply"))
    with pytest.raises(ValueError):
        copilot.reply_as_officer("t1", {"action": "send_back", "officer": "R. Menon"})  # no feedback text


def test_a_feedback_failure_does_not_break_the_conversation(monkeypatch, langsmith):
    langsmith.fail = ConnectionError("down")
    copilot = offline_copilot()
    copilot.give_feedback(RUN, True, "x")  # warns, does not raise
    assert copilot.ask("q", customer_id="CUST-1002").status == "answered"


# ---------------------------------------------------------------- the command line


class FakeCopilot:
    def __init__(self):
        self.ratings = []

    def ask(self, text, customer_id, thread_id=None, on_message=None):
        return Turn("t1", "answered", {"verdict": "covered", "payable_amount": 1, "cited_clauses": [], "answer": "a"}, run_id=RUN)

    def give_feedback(self, run_id, helpful, comment=None):
        self.ratings.append((run_id, helpful, comment))


def test_ask_can_rate_the_answer(monkeypatch):
    fake = FakeCopilot()
    monkeypatch.setattr(cli, "Copilot", lambda: fake)
    assert cli.main(["ask", "q", "--customer", "CUST-1001", "--helpful", "no", "--comment", "too vague"]) == 0
    assert fake.ratings == [(RUN, False, "too vague")]


def test_ask_without_helpful_records_nothing(monkeypatch):
    fake = FakeCopilot()
    monkeypatch.setattr(cli, "Copilot", lambda: fake)
    assert cli.main(["ask", "q", "--customer", "CUST-1001"]) == 0
    assert fake.ratings == []


def test_a_comment_without_a_rating_is_refused(monkeypatch, capsys):
    monkeypatch.setattr(cli, "Copilot", lambda: pytest.fail("must refuse before asking anything"))
    with pytest.raises(SystemExit) as stop:
        cli.main(["ask", "q", "--customer", "CUST-1001", "--comment", "hm"])
    assert stop.value.code == 2 and "--helpful" in capsys.readouterr().err


@pytest.mark.parametrize(
    "typed, expected",
    [(["y", "great"], [(RUN, True, "great")]), (["no", ""], [(RUN, False, None)]), ([""], []), (["maybe"], [])],
)
def test_chat_asks_after_each_answer(monkeypatch, typed, expected):
    fake = FakeCopilot()
    monkeypatch.setattr(cli, "Copilot", lambda: fake)
    answers = iter(["My claim?", *typed, "/quit"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    assert cli.cmd_chat(SimpleNamespace(customer="CUST-1001")) == 0
    assert fake.ratings == expected
