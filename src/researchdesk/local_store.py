"""A VectorStore that runs on your own machine: Chroma for storage and search, small open
models (through fastembed) for embedding and reranking. No account or API key needed.

Chroma's metadata filters use the same operators as Pinecone's ($and, $in, $eq, $gte, $lte),
so SearchFilter.to_pinecone() works unchanged for both stores.

The models download once on first use (about 150 MB in total) into the model cache folder.
"""

import math
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any, Protocol

from .store import TEXT_FIELD, Hit

COLLECTION = "halvora"


class Embedder(Protocol):
    def embed_passages(self, texts: Sequence[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class Reranker(Protocol):
    def scores(self, query: str, texts: Sequence[str]) -> list[float]: ...


class FastEmbedEmbedder:
    def __init__(self, model: str, cache_dir: str | None = None) -> None:
        from fastembed import TextEmbedding

        self._model = TextEmbedding(model_name=model, cache_dir=cache_dir)

    def embed_passages(self, texts: Sequence[str]) -> list[list[float]]:
        return [v.tolist() for v in self._model.passage_embed(list(texts))]

    def embed_query(self, text: str) -> list[float]:
        return next(iter(self._model.query_embed(text))).tolist()


class FastEmbedReranker:
    def __init__(self, model: str, cache_dir: str | None = None) -> None:
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        self._model = TextCrossEncoder(model_name=model, cache_dir=cache_dir)

    def scores(self, query: str, texts: Sequence[str]) -> list[float]:
        # Cross-encoders return logits; squash them to 0..1 so scores read like Pinecone's.
        return [1 / (1 + math.exp(-float(s))) for s in self._model.rerank(query, list(texts))]


class LocalStore:
    """VectorStore backed by Chroma, with fastembed models for embedding and reranking."""

    def __init__(self, *, client: Any, embedder: Embedder, reranker: Reranker, collection: str = COLLECTION) -> None:
        self._client = client
        self._embedder = embedder
        self._reranker = reranker
        self._name = collection
        self._collection: Any = None

    @property
    def collection(self) -> Any:
        if self._collection is None:
            self._collection = self._client.get_or_create_collection(
                name=self._name, embedding_function=None, configuration={"hnsw": {"space": "cosine"}}
            )
        return self._collection

    def ensure_index(self) -> bool:
        exists = self._name in {c.name if hasattr(c, "name") else str(c) for c in self._client.list_collections()}
        _ = self.collection
        return not exists

    def upsert(self, records: Sequence[Mapping[str, Any]]) -> None:
        if not records:
            return
        texts = [r[TEXT_FIELD] for r in records]
        self.collection.upsert(
            ids=[r["_id"] for r in records],
            embeddings=self._embedder.embed_passages(texts),
            documents=texts,
            metadatas=[{k: v for k, v in r.items() if k not in ("_id", TEXT_FIELD)} for r in records],
        )

    def list_ids(self) -> set[str]:
        return set(self.collection.get(include=[])["ids"])

    def delete(self, ids: Iterable[str]) -> None:
        ids = sorted(ids)
        if ids:
            self.collection.delete(ids=ids)

    def search(self, query: str, *, top_k: int, filter: Mapping[str, Any] | None) -> list[Hit]:
        if self.collection.count() == 0:
            return []
        result = self.collection.query(
            query_embeddings=[self._embedder.embed_query(query)],
            n_results=top_k,
            where=dict(filter) if filter else None,
            include=["documents", "metadatas", "distances"],
        )
        ids, docs, metas, dists = (result[k][0] for k in ("ids", "documents", "metadatas", "distances"))
        # Cosine distance is 1 - similarity.
        return [
            Hit(id=i, score=round(1 - float(d), 6), text=t, metadata=dict(m or {}))
            for i, t, m, d in zip(ids, docs, metas, dists, strict=True)
        ]

    def rerank(self, query: str, hits: Sequence[Hit], *, top_n: int) -> list[Hit]:
        if not hits:
            return []
        scores = self._reranker.scores(query, [h.text for h in hits])
        order = sorted(range(len(hits)), key=lambda i: scores[i], reverse=True)[:top_n]
        return [
            Hit(id=hits[i].id, score=round(scores[i], 6), text=hits[i].text, metadata=hits[i].metadata) for i in order
        ]


def local_store_from_settings(settings: Any) -> LocalStore:
    import chromadb
    from chromadb.config import Settings as ChromaSettings

    Path(settings.chroma_dir).mkdir(parents=True, exist_ok=True)
    cache = settings.model_cache_dir or None
    return LocalStore(
        # Chroma sends anonymous usage telemetry unless told not to.
        client=chromadb.PersistentClient(path=settings.chroma_dir, settings=ChromaSettings(anonymized_telemetry=False)),
        embedder=FastEmbedEmbedder(settings.local_embed_model, cache_dir=cache),
        reranker=FastEmbedReranker(settings.local_rerank_model, cache_dir=cache),
    )
