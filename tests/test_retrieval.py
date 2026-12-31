from datetime import date
from pathlib import Path

import pytest

from researchdesk.chunking import chunk_corpus
from researchdesk.ingest import ingest
from researchdesk.retrieval import Retriever, SearchFilter

from .fakes import FakeStore, matches_filter

CORPUS = Path(__file__).resolve().parents[1] / "corpus"


class MonthlyLimit(Exception):
    status_code = 429
    reason = "MONTHLY_LIMIT_EXCEEDED"


@pytest.fixture
def store():
    s = FakeStore()
    ingest(s, chunk_corpus(CORPUS, today=date(2026, 12, 31)))
    s.calls.clear()
    return s


# --- SearchFilter -------------------------------------------------------------------


def test_empty_filter_is_none():
    assert SearchFilter().to_pinecone() is None


def test_single_clause_is_not_wrapped():
    assert SearchFilter(department=["hr"]).to_pinecone() == {"department": {"$in": ["hr"]}}


def test_combined_filter():
    f = SearchFilter(
        doc_type=["policy"],
        product=["HV-620"],
        current_only=True,
        effective_on_or_before=date(2026, 7, 15),
        effective_on_or_after=date(2025, 1, 1),
    )
    assert f.to_pinecone() == {
        "$and": [
            {"doc_type": {"$in": ["policy"]}},
            {"product": {"$in": ["HV-620"]}},
            {"is_current": {"$eq": True}},
            {"effective_date": {"$lte": 20260715}},
            {"effective_date": {"$gte": 20250101}},
        ]
    }


def test_filter_rejects_unknown_values():
    with pytest.raises(ValueError):
        SearchFilter(department=["marketing"])


def test_filter_json_schema_is_flat():
    # The agent fills this in from its JSON schema; no dict-typed fields (they can come back empty).
    schema = SearchFilter.model_json_schema()
    assert all(p.get("type") != "object" for p in schema["properties"].values())


# --- Retriever ----------------------------------------------------------------------


def test_reranks_top_k_down_to_top_n(store):
    r = Retriever(store, top_k=20, top_n=5).retrieve("refund window for Pro customers")
    assert r.reranked and len(r.hits) == 5 and r.candidates == 20
    search = next(arg for name, arg in store.calls if name == "search")
    assert search["top_k"] == 20
    rerank = next(arg for name, arg in store.calls if name == "rerank")
    assert rerank == {"query": "refund window for Pro customers", "n": 20, "top_n": 5}


def test_filter_reaches_the_store(store):
    f = SearchFilter(department=["hr"], current_only=True)
    r = Retriever(store).retrieve("how many days of annual leave", f)
    assert r.hits and all(h.metadata["department"] == "hr" for h in r.hits)
    search = next(arg for name, arg in store.calls if name == "search")
    assert search["filter"] == f.to_pinecone()


def test_current_only_drops_the_old_refund_policy(store):
    r = Retriever(store, top_n=10).retrieve("refund policy refund window days", SearchFilter(current_only=True))
    ids = {h.metadata["doc_id"] for h in r.hits}
    assert "refund-policy-v2" in ids and "refund-policy-v1" not in ids


def test_as_of_date_finds_the_policy_that_applied_then(store):
    f = SearchFilter(doc_type=["policy"], effective_on_or_before=date(2026, 5, 20))
    r = Retriever(store, top_n=20).retrieve("refund window days", f)
    ids = {h.metadata["doc_id"] for h in r.hits}
    assert "refund-policy-v1" in ids and "refund-policy-v2" not in ids


def test_rerank_disabled_keeps_similarity_order(store):
    r = Retriever(store, top_k=20, top_n=5, rerank_enabled=False).retrieve("robot vacuum battery")
    assert not r.reranked and r.rerank_note is None
    assert len(r.hits) == 5
    assert [h.score for h in r.hits] == sorted((h.score for h in r.hits), reverse=True)
    assert all(name != "rerank" for name, _ in store.calls)


def test_rerank_failure_falls_back_to_similarity_order(store):
    store.rerank_error = MonthlyLimit("429 MONTHLY_LIMIT_EXCEEDED")
    r = Retriever(store, top_n=5).retrieve("warranty claim")
    assert not r.reranked
    assert r.rerank_note == "monthly rerank limit reached"
    assert len(r.hits) == 5


def test_no_candidates_skips_rerank(store):
    f = SearchFilter(product=["HV-999"])
    r = Retriever(store).retrieve("anything", f)
    assert r.hits == [] and r.candidates == 0 and not r.reranked
    assert all(name != "rerank" for name, _ in store.calls)


def test_empty_query_is_rejected(store):
    with pytest.raises(ValueError):
        Retriever(store).retrieve("   ")


# --- the fake's filter matches Pinecone's semantics for the operators we use ----------


@pytest.mark.parametrize(
    ("record", "flt", "expected"),
    [
        ({"a": "x"}, {"a": {"$in": ["x", "y"]}}, True),
        ({"a": "z"}, {"a": {"$in": ["x", "y"]}}, False),
        ({"d": 20260701}, {"d": {"$lte": 20260701}}, True),
        ({"d": 20260702}, {"d": {"$lte": 20260701}}, False),
        ({"c": True, "d": 1}, {"$and": [{"c": {"$eq": True}}, {"d": {"$gte": 1}}]}, True),
        ({"c": False, "d": 1}, {"$and": [{"c": {"$eq": True}}, {"d": {"$gte": 1}}]}, False),
    ],
)
def test_fake_filter(record, flt, expected):
    assert matches_filter(record, flt) is expected
