"""The two sources the team works from: customer records and policy wordings.

Both are fictional. `customers.json` is a snapshot of the policy system on 1 December 2026,
so policy ages never drift and the right answer to a test question never changes.
"""

import json
from functools import lru_cache

from langchain_core.documents import Document
from langchain_core.vectorstores import InMemoryVectorStore
from langchain_text_splitters import MarkdownHeaderTextSplitter

from claim_copilot.config import DATA_DIR, get_embeddings

PLAN_IDS = ("silver", "gold", "platinum")


@lru_cache
def load_customers() -> dict[str, dict]:
    """Every customer record, keyed by customer ID, for example 'CUST-1001'."""
    customers = json.loads((DATA_DIR / "customers.json").read_text(encoding="utf-8"))["customers"]
    return {customer["customer_id"]: customer for customer in customers}


def load_policy_clauses() -> list[Document]:
    """Cut the three policy wordings into one chunk per clause.

    '##' starts a section and '###' starts a clause such as 'SLV-4.1'. A clause is the unit a
    claims team reasons with and cites, so we never split one in half or merge two.
    """
    splitter = MarkdownHeaderTextSplitter([("##", "section"), ("###", "clause")], strip_headers=False)
    clauses = []
    for path in sorted((DATA_DIR / "policies").glob("*.md")):
        for chunk in splitter.split_text(path.read_text(encoding="utf-8")):
            if "clause" in chunk.metadata:  # skip the title block
                chunk.metadata["plan_id"] = path.stem  # silver, gold or platinum
                chunk.metadata["clause_id"] = chunk.metadata["clause"].split(":")[0]  # for example SLV-4.1
                clauses.append(chunk)
    return clauses


@lru_cache
def get_vector_store() -> InMemoryVectorStore:
    """Embed every clause once per process and keep the vectors in memory (132 chunks)."""
    store = InMemoryVectorStore(get_embeddings())
    store.add_documents(load_policy_clauses())
    return store
