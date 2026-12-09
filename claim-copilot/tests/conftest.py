"""Shared offline-test setup: no moderation call, and no run is ever sent to LangSmith."""

from types import SimpleNamespace

import pytest

from claim_copilot import app, config


@pytest.fixture(autouse=True)
def no_moderation_key(monkeypatch):
    """With no key moderation is skipped, so a developer's real key in .env is never used by a test."""
    monkeypatch.setattr(config, "MODERATION_API_KEY", "")


class Traces:
    """Stands in for langsmith.trace: records each run we open and what is added to it, and sends nothing."""

    def __init__(self):
        self.calls = []

    def __call__(self, name, **kwargs):
        call = SimpleNamespace(name=name, kwargs=kwargs, metadata_added=[], outputs_added=[], ended=False, added_after_end=False)
        self.calls.append(call)
        return _FakeRun(call)


class _FakeRun:
    def __init__(self, call):
        self.call = call

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.call.ended = True
        return False  # never swallow an error

    def add_metadata(self, metadata):
        self.call.added_after_end |= self.call.ended
        self.call.metadata_added.append(metadata)

    def add_outputs(self, outputs):
        self.call.added_after_end |= self.call.ended
        self.call.outputs_added.append(outputs)


@pytest.fixture(autouse=True)
def traces(monkeypatch):
    recorder = Traces()
    monkeypatch.setattr(app, "trace", recorder)
    return recorder
