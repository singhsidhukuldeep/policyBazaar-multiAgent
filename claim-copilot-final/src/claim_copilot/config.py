"""Settings for the whole copilot, read once from `.env`.

Every other module imports from here, so `.env` is loaded before the first model call.
That matters for LangSmith, which reads its settings once and then remembers them.
"""

import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env", override=True)  # .env wins over stale shell variables

DATA_DIR = Path(os.environ.get("DATA_DIR") or PROJECT_ROOT / "data")

PROVIDER = os.environ.get("PROVIDER", "openai").strip().lower()
MODEL = os.environ.get("MODEL", "gpt-6-luna").strip()
EMBEDDING_MODEL = os.environ.get("EMBEDDING_MODEL", "text-embedding-3-small").strip()
# The model that grades answers in evaluations (evals/). Not MODEL: when two experiments
# compare two models, the judge must stay the same or the scores are not comparable.
JUDGE_MODEL = os.environ.get("JUDGE_MODEL", "").strip() or "gpt-6-luna"

RECURSION_LIMIT = 30  # the most steps one run of the graph may take; the supervisor watches what is left

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


def _connection() -> dict:
    """The API key, and for OpenRouter the address, that every OpenAI client needs."""
    if PROVIDER == "openrouter":
        key = os.environ.get("OPENROUTER_API_KEY", "").strip()
        if not key:
            raise RuntimeError("PROVIDER=openrouter but OPENROUTER_API_KEY is empty. Fill it in .env.")
        return {"api_key": key, "base_url": OPENROUTER_BASE_URL}
    if PROVIDER != "openai":
        raise RuntimeError(f"PROVIDER must be 'openai' or 'openrouter', not {PROVIDER!r}. Fix it in .env.")
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("OPENAI_API_KEY is empty. Copy .env.example to .env and fill it in.")
    return {"api_key": key}


def _model_name(name: str) -> str:
    """OpenRouter names models as 'openai/gpt-6-luna'; OpenAI as 'gpt-6-luna'."""
    if PROVIDER == "openrouter" and "/" not in name:
        return f"openai/{name}"
    return name


@lru_cache
def get_llm():
    """The chat model every agent shares. Created on first use, so tests never need a key."""
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(model=_model_name(MODEL), **_connection())


@lru_cache
def get_judge_llm():
    """The judge model for evaluations (JUDGE_MODEL)."""
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(model=_model_name(JUDGE_MODEL), **_connection())


@lru_cache
def get_embeddings():
    """The embedding model behind the policy search."""
    from langchain_openai import OpenAIEmbeddings

    # check_embedding_ctx_length=False sends plain text, which OpenRouter needs.
    return OpenAIEmbeddings(model=_model_name(EMBEDDING_MODEL), check_embedding_ctx_length=False, **_connection())


# ---------------------------------------------------------------------------
# Switches read at call time, so a test can change them with monkeypatch.setenv.
# ---------------------------------------------------------------------------


def _flag(name: str, default: bool) -> bool:
    value = os.environ.get(name, "").strip().lower()
    return default if not value else value not in ("false", "0", "no", "off")


def guardrails_enabled() -> bool:
    """GUARDRAILS_ENABLED: the input and output guardrails (on unless switched off)."""
    return _flag("GUARDRAILS_ENABLED", True)


def tracing_enabled() -> bool:
    """LANGSMITH_TRACING with a LANGSMITH_API_KEY: runs are traced, so feedback has something to attach to."""
    return _flag("LANGSMITH_TRACING", False) and bool(os.environ.get("LANGSMITH_API_KEY", "").strip())


def moderation_api_key() -> str:
    """The key for OpenAI's Moderation API: MODERATION_API_KEY, else the OpenAI key when PROVIDER=openai."""
    key = os.environ.get("MODERATION_API_KEY", "").strip()
    if not key and PROVIDER == "openai":
        key = os.environ.get("OPENAI_API_KEY", "").strip()
    return key
