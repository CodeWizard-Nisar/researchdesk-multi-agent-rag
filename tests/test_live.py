"""Smoke test against the real Pinecone index. Skipped unless RUN_LIVE_TESTS=1 and PINECONE_API_KEY is set.

It ingests the corpus (idempotent) and uses 2 rerank requests of the free plan's 500 a month.
"""

import os
import time
from datetime import date
from pathlib import Path

import pytest

from researchdesk.chunking import chunk_corpus
from researchdesk.config import Settings
from researchdesk.ingest import ingest
from researchdesk.retrieval import Retriever, SearchFilter
from researchdesk.store import pinecone_store_from_settings

CORPUS = Path(__file__).resolve().parents[1] / "corpus"
settings = Settings()

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.environ.get("RUN_LIVE_TESTS") != "1" or settings.pinecone_api_key is None,
        reason="set RUN_LIVE_TESTS=1 and PINECONE_API_KEY to run against Pinecone",
    ),
]


@pytest.fixture(scope="module")
def retriever():
    store = pinecone_store_from_settings(settings)
    chunks = chunk_corpus(CORPUS, max_tokens=settings.chunk_max_tokens, today=date.today())
    ingest(store, chunks)
    # Writes are applied in the background; wait until a search sees them.
    for _ in range(30):
        if store.search("refund policy", top_k=1, filter=None):
            break
        time.sleep(2)
    return Retriever(store, top_k=settings.search_top_k, top_n=settings.rerank_top_n, rerank_enabled=True)


def test_current_refund_policy_ranks_first(retriever):
    result = retriever.retrieve(
        "How many days does a Pro customer have to return a product?", SearchFilter(current_only=True)
    )
    assert result.hits, "no hits"
    assert result.hits[0].metadata["doc_id"] == "refund-policy-v2"
    assert all(h.metadata["is_current"] for h in result.hits)


def test_product_filter(retriever):
    result = retriever.retrieve("battery life", SearchFilter(product=["HV-620"]))
    assert result.hits and all(h.metadata["product"] == "HV-620" for h in result.hits)
