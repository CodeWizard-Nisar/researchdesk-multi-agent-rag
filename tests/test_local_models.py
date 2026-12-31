"""The local store with the real embedding and rerank models. Skipped unless RUN_MODEL_TESTS=1,
because the first run downloads about 150 MB of models."""

import os
from datetime import date
from pathlib import Path

import chromadb
import pytest
from chromadb.config import Settings as ChromaSettings

from researchdesk.chunking import chunk_corpus
from researchdesk.config import Settings
from researchdesk.ingest import ingest
from researchdesk.local_store import FastEmbedEmbedder, FastEmbedReranker, LocalStore
from researchdesk.retrieval import Retriever, SearchFilter

CORPUS = Path(__file__).resolve().parents[1] / "corpus"

pytestmark = [
    pytest.mark.models,
    pytest.mark.skipif(os.environ.get("RUN_MODEL_TESTS") != "1", reason="set RUN_MODEL_TESTS=1 to run the real models"),
]


@pytest.fixture(scope="module")
def retriever():
    s = Settings()
    store = LocalStore(
        client=chromadb.EphemeralClient(settings=ChromaSettings(anonymized_telemetry=False)),
        embedder=FastEmbedEmbedder(s.local_embed_model, cache_dir=s.model_cache_dir),
        reranker=FastEmbedReranker(s.local_rerank_model, cache_dir=s.model_cache_dir),
        collection="models-test",
    )
    ingest(store, chunk_corpus(CORPUS, today=date(2026, 12, 31)))
    return Retriever(store, top_k=20, top_n=5)


@pytest.mark.parametrize(
    ("question", "search_filter", "expected_doc", "within"),
    [
        (
            "How many days does a Pro customer have to return a product?",
            SearchFilter(current_only=True),
            "refund-policy-v2",
            1,
        ),
        ("How many days of annual leave do employees get?", SearchFilter(department=["hr"]), "hr-leave-policy", 1),
        (
            "What should I do when a parcel is marked delivered but the customer never got it?",
            SearchFilter(),
            "playbook-order-delays",
            1,
        ),
        # Ambiguous: battery runtime (spec) or battery warranty (warranty policy). Both are useful hits.
        ("How long does the robot vacuum battery last?", SearchFilter(), "spec-hv-620", 3),
        ("What is the battery runtime of the Glide robot vacuum?", SearchFilter(), "spec-hv-620", 1),
    ],
)
def test_right_document_ranks_near_the_top(retriever, question, search_filter, expected_doc, within):
    result = retriever.retrieve(question, search_filter)
    assert result.reranked
    top = [h.metadata["doc_id"] for h in result.hits[:within]]
    assert expected_doc in top, [h.id for h in result.hits]
    assert all(0.0 <= h.score <= 1.0 for h in result.hits)
