"""What is cached, and what must never be.

Expensive things that are the same for every question are built once per process: the model
clients, the clause index, the compiled agents, the PII engine. Anything that depends on the
customer, the conversation or a switch read at call time is never cached.
"""

from langchain_core.embeddings import DeterministicFakeEmbedding

from claim_copilot import config, data, specialists, tools


class CountingEmbeddings(DeterministicFakeEmbedding):
    """A fake embedding model that counts how often the clause index is embedded."""

    index_builds: int = 0

    def embed_documents(self, texts):
        self.index_builds += 1
        return super().embed_documents(texts)


def test_the_clause_index_is_embedded_once_for_many_searches(monkeypatch):
    fake = CountingEmbeddings(size=16)
    monkeypatch.setattr(data, "get_embeddings", lambda: fake)
    data.get_vector_store.cache_clear()
    try:
        for query in ("waiting period for joint replacement", "room rent limit", "co-payment for senior citizens"):
            tools.search_policy_wording.invoke({"query": query, "plan_id": "silver"})
        assert fake.index_builds == 1
    finally:
        data.get_vector_store.cache_clear()  # later tests must not search the fake index


def test_shared_objects_are_built_once():
    assert data.load_customers() is data.load_customers()
    for build in (config.get_llm, config.get_embeddings, specialists.policy_expert, specialists.customer_agent):
        assert hasattr(build, "cache_info"), f"{build.__name__} is rebuilt on every call"


def test_switches_are_read_at_call_time_never_cached(monkeypatch):
    monkeypatch.setenv("GUARDRAILS_ENABLED", "false")
    assert config.guardrails_enabled() is False
    monkeypatch.setenv("GUARDRAILS_ENABLED", "true")
    assert config.guardrails_enabled() is True
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    assert config.tracing_enabled() is False


def test_customer_tools_are_not_cached():
    # A cache keyed on nothing would hand every customer the first customer's records.
    for tool in (tools.get_policy_details, tools.get_insured_members, tools.search_policy_wording):
        assert not hasattr(tool.func, "cache_info")
