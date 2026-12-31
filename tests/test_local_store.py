"""LocalStore against a real in-memory Chroma. The models are replaced by small deterministic
stand-ins, so these tests download nothing and run in a second."""

import hashlib
import math
import re
import uuid
from datetime import date
from pathlib import Path

import chromadb
import pytest
from chromadb.config import Settings as ChromaSettings

from researchdesk.chunking import chunk_corpus
from researchdesk.ingest import ingest
from researchdesk.local_store import LocalStore
from researchdesk.retrieval import Retriever, SearchFilter

CORPUS = Path(__file__).resolve().parents[1] / "corpus"
_WORD = re.compile(r"[a-z0-9]+")
DIM = 256


def _bag_of_words(text: str) -> list[float]:
    vec = [0.0] * DIM
    for word in _WORD.findall(text.lower()):
        vec[int(hashlib.md5(word.encode()).hexdigest(), 16) % DIM] += 1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


class HashEmbedder:
    def embed_passages(self, texts):
        return [_bag_of_words(t) for t in texts]

    def embed_query(self, text):
        return _bag_of_words(text)


class OverlapReranker:
    def scores(self, query, texts):
        q = set(_WORD.findall(query.lower()))
        return [len(q & set(_WORD.findall(t.lower()))) / (len(q) or 1) for t in texts]


@pytest.fixture(scope="module")
def client():
    return chromadb.EphemeralClient(settings=ChromaSettings(anonymized_telemetry=False))


@pytest.fixture
def store(client):
    # A fresh collection per test, so tests don't see each other's data.
    return LocalStore(
        client=client, embedder=HashEmbedder(), reranker=OverlapReranker(), collection=f"t{uuid.uuid4().hex[:12]}"
    )


@pytest.fixture(scope="module")
def chunks():
    return chunk_corpus(CORPUS, today=date(2026, 12, 31))


def test_ensure_index_reports_creation_once(store):
    assert store.ensure_index() is True
    assert store.ensure_index() is False


def test_ingest_and_rerun(store, chunks):
    first = ingest(store, chunks)
    assert first.index_created and first.upserted == len(chunks)
    assert store.list_ids() == {c.id for c in chunks}
    second = ingest(store, chunks[:-1])
    assert not second.index_created and second.deleted == 1
    assert chunks[-1].id not in store.list_ids()


def test_metadata_round_trips(store, chunks):
    ingest(store, chunks)
    hit = store.search("refund window by support tier", top_k=1, filter={"doc_id": {"$eq": "refund-policy-v2"}})[0]
    assert hit.id == "refund-policy-v2#00"
    assert hit.metadata["is_current"] is True
    assert hit.metadata["effective_date"] == 20260701
    assert hit.text.startswith("Refund and Returns Policy (version 2.0")


def test_search_on_empty_store(store):
    store.ensure_index()
    assert store.search("anything", top_k=5, filter=None) == []


def test_scores_are_similarities(store, chunks):
    ingest(store, chunks)
    hits = store.search("robot vacuum battery suction", top_k=5, filter=None)
    assert hits[0].metadata["product"] == "HV-620"
    assert all(-1.0 <= h.score <= 1.0 for h in hits)
    assert [h.score for h in hits] == sorted((h.score for h in hits), reverse=True)


@pytest.mark.parametrize(
    ("search_filter", "check"),
    [
        (SearchFilter(department=["hr"]), lambda m: m["department"] == "hr"),
        (SearchFilter(product=["HV-620", "HV-700"]), lambda m: m["product"] in ("HV-620", "HV-700")),
        (SearchFilter(current_only=True), lambda m: m["is_current"] is True),
        (SearchFilter(effective_on_or_before=date(2025, 6, 1)), lambda m: m["effective_date"] <= 20250601),
        (
            SearchFilter(doc_type=["policy"], confidentiality=["public"], current_only=True),
            lambda m: m["doc_type"] == "policy" and m["confidentiality"] == "public" and m["is_current"],
        ),
    ],
)
def test_pinecone_style_filters_work_in_chroma(store, chunks, search_filter, check):
    ingest(store, chunks)
    hits = store.search("policy days customer", top_k=40, filter=search_filter.to_pinecone())
    assert hits and all(check(h.metadata) for h in hits)


def test_current_only_versus_as_of_date(store, chunks):
    ingest(store, chunks)
    retriever = Retriever(store, top_n=10)
    now = {h.metadata["doc_id"] for h in retriever.retrieve("refund window", SearchFilter(current_only=True)).hits}
    then = {
        h.metadata["doc_id"]
        for h in retriever.retrieve("refund window", SearchFilter(effective_on_or_before=date(2026, 5, 1))).hits
    }
    assert "refund-policy-v2" in now and "refund-policy-v1" not in now
    assert "refund-policy-v1" in then and "refund-policy-v2" not in then


def test_rerank_orders_by_reranker_score(store, chunks):
    ingest(store, chunks)
    candidates = store.search("warranty claim replacement", top_k=20, filter=None)
    ranked = store.rerank("warranty claim replacement", candidates, top_n=5)
    assert len(ranked) == 5
    assert [h.score for h in ranked] == sorted((h.score for h in ranked), reverse=True)
    assert {h.id for h in ranked} <= {h.id for h in candidates}


def test_rerank_of_nothing(store):
    assert store.rerank("q", [], top_n=5) == []
