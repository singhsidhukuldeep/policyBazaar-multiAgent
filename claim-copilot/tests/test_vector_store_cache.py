"""The clause index is embedded once per process, not on every search (that was over a second per search)."""

import threading
import time

import pytest

from claim_copilot import data


@pytest.fixture
def builds(monkeypatch):
    """Replace the real build (a network call) with a counter, and start each test with no index built."""
    calls = []

    def fake_build():
        calls.append(1)
        time.sleep(0.05)  # long enough for concurrent first calls to overlap
        return object()

    monkeypatch.setattr(data, "_build_vector_store", fake_build)
    monkeypatch.setattr(data, "_store", None)
    return calls


def test_the_index_is_built_once_however_many_searches_use_it(builds):
    first = data.get_vector_store()
    assert all(data.get_vector_store() is first for _ in range(10))
    assert len(builds) == 1


def test_concurrent_first_calls_build_it_once(builds):
    results = []
    threads = [threading.Thread(target=lambda: results.append(data.get_vector_store())) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(builds) == 1 and len({id(r) for r in results}) == 1 and len(results) == 4


def test_a_failed_build_is_not_remembered(monkeypatch):
    monkeypatch.setattr(data, "_store", None)
    attempts = []

    def flaky_build():
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("OPENAI_API_KEY is empty")
        return object()

    monkeypatch.setattr(data, "_build_vector_store", flaky_build)
    with pytest.raises(RuntimeError):
        data.get_vector_store()
    assert data.get_vector_store() is data.get_vector_store()  # fixed the key: the next call works, and is then cached
    assert len(attempts) == 2


def test_every_search_goes_through_the_shared_index(monkeypatch):
    """search_policy_wording must ask get_vector_store() (cached) each time, not build its own."""
    from claim_copilot import tools

    class FakeStore:
        def similarity_search(self, query, k, filter):
            return []

    shared = FakeStore()
    asked = []
    monkeypatch.setattr(tools, "get_vector_store", lambda: asked.append(1) or shared)
    for plan in ("silver", "gold", "platinum"):
        tools.search_policy_wording.invoke({"query": "waiting period", "plan_id": plan})
    assert len(asked) == 3
