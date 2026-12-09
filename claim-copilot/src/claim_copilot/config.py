"""Settings for the whole copilot, read once from `.env`.

Every other module imports from here, so `.env` is loaded before the first model call.
That matters for LangSmith, which reads its settings once and then remembers them.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env", override=True)  # .env wins over stale shell variables

DATA_DIR = Path(os.environ.get("DATA_DIR") or PROJECT_ROOT / "data")

PROVIDER = os.environ.get("PROVIDER", "openai").strip().lower()
MODEL = os.environ.get("MODEL", "gpt-6-luna").strip()
EMBEDDING_MODEL = os.environ.get("EMBEDDING_MODEL", "text-embedding-3-small").strip()
# Grades the evals in evals/. Its own setting, never derived from MODEL, so changing MODEL cannot move the judge.
JUDGE_MODEL = os.environ.get("JUDGE_MODEL", "gpt-6-luna").strip()

# The input and output guardrails (guards.py). Moderation uses its own key, or OPENAI_API_KEY; with neither it is skipped.
GUARDRAILS_ENABLED = os.environ.get("GUARDRAILS_ENABLED", "true").strip().lower() not in ("false", "0", "no", "off")
MODERATION_API_KEY = (os.environ.get("MODERATION_API_KEY") or os.environ.get("OPENAI_API_KEY") or "").strip()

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


def get_llm():
    """The chat model the agents use. Created when needed, so tests never need a key."""
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(model=_model_name(MODEL), **_connection())


def get_judge_llm():
    """The model that grades the evals in `evals/`. Same provider and key as the agents, but its own setting."""
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(model=_model_name(JUDGE_MODEL), **_connection())


def get_embeddings():
    """The embedding model behind the policy search."""
    from langchain_openai import OpenAIEmbeddings

    # check_embedding_ctx_length=False sends plain text, which OpenRouter needs.
    return OpenAIEmbeddings(model=_model_name(EMBEDDING_MODEL), check_embedding_ctx_length=False, **_connection())
