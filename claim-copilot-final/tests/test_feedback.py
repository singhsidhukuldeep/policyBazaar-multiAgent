"""Feedback is a side channel: queued when tracing is on, and it never breaks a conversation."""

import pytest

from claim_copilot import feedback


class FakeClient:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def create_feedback(self, run_id, **kwargs):
        if self.fail:
            raise ConnectionError("LangSmith is unreachable")
        self.calls.append((run_id, kwargs))


@pytest.fixture
def fake_client(monkeypatch):
    client = FakeClient()
    monkeypatch.setattr(feedback, "_client", lambda: client)
    monkeypatch.setenv("LANGSMITH_API_KEY", "test-key")
    monkeypatch.setenv("LANGSMITH_AGENT_ID", "claim-copilot")
    monkeypatch.setenv("LANGSMITH_AGENT_ENVIRONMENT", "local")
    return client


def test_nothing_is_sent_when_tracing_is_off(fake_client, monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    assert feedback.record_customer_feedback("run-1", helpful=True) is False
    assert fake_client.calls == []


def test_a_customer_rating_goes_to_the_run_it_is_about(fake_client, monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    assert feedback.record_customer_feedback("run-1", helpful=False, comment="  Too vague  ") is True
    run_id, sent = fake_client.calls[0]
    assert run_id == "run-1"
    assert sent["key"] == "customer_helpful" and sent["score"] == 0 and sent["comment"] == "Too vague"
    assert sent["trace_id"] == "run-1"  # lets LangSmith queue it in the background: nobody waits on it
    assert sent["address"]["id"] == "claim-copilot"  # filed under the agent from .env


def test_an_officer_send_back_is_recorded_with_the_feedback(fake_client, monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    feedback.record_officer_action("run-2", "send_back", "It was a road accident.")
    _, sent = fake_client.calls[0]
    assert sent["key"] == "officer_action" and sent["value"] == "send_back" and sent["comment"] == "It was a road accident."


def test_a_langsmith_failure_never_breaks_the_conversation(monkeypatch):
    monkeypatch.setattr(feedback, "_client", lambda: FakeClient(fail=True))
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGSMITH_API_KEY", "test-key")
    assert feedback.record_customer_feedback("run-3", helpful=True) is False  # logged, not raised


def test_no_run_means_nothing_to_rate(fake_client, monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    assert feedback.record_customer_feedback(None, helpful=True) is False
    assert fake_client.calls == []
