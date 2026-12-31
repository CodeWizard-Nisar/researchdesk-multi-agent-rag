from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from researchdesk.chunking import chunk_corpus
from researchdesk.ingest import ingest
from researchdesk.store import UPSERT_BATCH, Hit, PineconeStore

from .fakes import FakeStore

CORPUS = Path(__file__).resolve().parents[1] / "corpus"


@pytest.fixture(scope="module")
def chunks():
    return chunk_corpus(CORPUS, today=date(2026, 12, 31))


# --- ingest() against the fake store ---------------------------------------------------


def test_first_run_creates_the_index_and_upserts_everything(chunks):
    store = FakeStore()
    report = ingest(store, chunks)
    assert report.index_created and report.upserted == len(chunks) and report.deleted == 0
    assert report.documents == 40
    assert set(store.records) == {c.id for c in chunks}
    # A brand-new index has nothing to clean up, so it is not listed.
    assert ("list_ids", None) not in store.calls


def test_rerun_is_idempotent(chunks):
    store = FakeStore()
    ingest(store, chunks)
    before = {k: dict(v) for k, v in store.records.items()}
    report = ingest(store, chunks)
    assert not report.index_created and report.deleted == 0
    assert store.records == before


def test_rerun_removes_chunks_that_no_longer_exist(chunks):
    store = FakeStore()
    ingest(store, chunks)
    store.records["retired-doc#00"] = {"_id": "retired-doc#00", "chunk_text": "old"}
    report = ingest(store, chunks[:-1])
    assert report.deleted == 2
    assert "retired-doc#00" not in store.records
    assert chunks[-1].id not in store.records


# --- PineconeStore with the SDK client mocked -----------------------------------------


@pytest.fixture
def pc(monkeypatch):
    client = MagicMock(name="Pinecone()")
    monkeypatch.setattr("pinecone.Pinecone", MagicMock(return_value=client))
    return client


def make_store():
    return PineconeStore(
        api_key="test",
        index_name="researchdesk",
        namespace="halvora",
        embed_model="llama-text-embed-v2",
        rerank_model="bge-reranker-v2-m3",
    )


def test_ensure_index_skips_existing_index(pc):
    pc.indexes.exists.return_value = True
    assert make_store().ensure_index() is False
    pc.indexes.create.assert_not_called()


def test_ensure_index_creates_integrated_embedding_index(pc):
    pc.indexes.exists.return_value = False
    assert make_store().ensure_index() is True
    kwargs = pc.indexes.create.call_args.kwargs
    assert kwargs["name"] == "researchdesk"
    assert kwargs["deployment"] == {"deployment_type": "managed", "cloud": "aws", "region": "us-east-1"}
    assert "chunk_text" in str(kwargs["schema"]) and "llama-text-embed-v2" in str(kwargs["schema"])


def test_upsert_sends_batches_of_96(pc, chunks):
    records = [c.record() for c in chunks] * 5  # more than two batches
    make_store().upsert(records)
    upsert = pc.index.return_value.documents.upsert
    sizes = [len(call.kwargs["documents"]) for call in upsert.call_args_list]
    assert sum(sizes) == len(records) and max(sizes) == UPSERT_BATCH
    assert all(call.kwargs["namespace"] == "halvora" for call in upsert.call_args_list)


def test_search_maps_matches_to_hits(pc):
    match = MagicMock(id="refund-policy-v2#00", score=0.82)
    match.to_dict.return_value = {
        "_id": "refund-policy-v2#00",
        "_score": 0.82,
        "chunk_text": "Refund and Returns Policy ...",
        "doc_id": "refund-policy-v2",
        "is_current": True,
        "effective_date": 20260701,
    }
    pc.index.return_value.documents.search.return_value = SimpleNamespace(matches=[match])
    hits = make_store().search("refund", top_k=20, filter={"is_current": {"$eq": True}})
    assert hits == [
        Hit(
            id="refund-policy-v2#00",
            score=0.82,
            text="Refund and Returns Policy ...",
            metadata={"doc_id": "refund-policy-v2", "is_current": True, "effective_date": 20260701},
        )
    ]
    kwargs = pc.index.return_value.documents.search.call_args.kwargs
    assert kwargs["top_k"] == 20 and kwargs["filter"] == {"is_current": {"$eq": True}}
    assert "chunk_text" in kwargs["include_fields"] and "is_current" in kwargs["include_fields"]


def test_rerank_maps_results_back_to_hits(pc):
    hits = [Hit(id=f"d#{i}", score=0.5, text=f"text {i}", metadata={"n": i}) for i in range(4)]
    pc.inference.rerank.return_value = SimpleNamespace(
        data=[SimpleNamespace(index=2, score=0.9), SimpleNamespace(index=0, score=0.4)]
    )
    out = make_store().rerank("q", hits, top_n=2)
    assert [(h.id, h.score, h.metadata) for h in out] == [("d#2", 0.9, {"n": 2}), ("d#0", 0.4, {"n": 0})]
    kwargs = pc.inference.rerank.call_args.kwargs
    assert kwargs["model"] == "bge-reranker-v2-m3" and kwargs["rank_fields"] == ["chunk_text"]
    assert kwargs["top_n"] == 2 and len(kwargs["documents"]) == 4


def test_rerank_of_nothing_makes_no_call(pc):
    assert make_store().rerank("q", [], top_n=5) == []
    pc.inference.rerank.assert_not_called()
