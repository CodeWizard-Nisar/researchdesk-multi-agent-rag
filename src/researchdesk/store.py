"""The vector store: a small interface over Pinecone, so tests can swap in a fake.

The index uses Pinecone's integrated embedding: we send text, Pinecone embeds it with
llama-text-embed-v2 on write and on search. Reranking is a separate call to
bge-reranker-v2-m3 through Pinecone Inference.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from .chunking import METADATA_FIELDS

TEXT_FIELD = "chunk_text"
# Pinecone accepts at most 96 records per upsert when it has to embed them.
UPSERT_BATCH = 96


@dataclass(frozen=True)
class Hit:
    id: str
    score: float
    text: str
    metadata: dict[str, Any] = field(default_factory=dict)


class VectorStore(Protocol):
    def ensure_index(self) -> bool:
        """Create the index if it is missing. True if it was created."""
        ...

    def upsert(self, records: Sequence[Mapping[str, Any]]) -> None: ...

    def list_ids(self) -> set[str]: ...

    def delete(self, ids: Iterable[str]) -> None: ...

    def search(self, query: str, *, top_k: int, filter: Mapping[str, Any] | None) -> list[Hit]: ...

    def rerank(self, query: str, hits: Sequence[Hit], *, top_n: int) -> list[Hit]: ...


class PineconeStore:
    """VectorStore backed by a Pinecone document index with integrated embedding."""

    def __init__(
        self,
        *,
        api_key: str,
        index_name: str,
        namespace: str,
        embed_model: str,
        rerank_model: str,
        cloud: str = "aws",
        region: str = "us-east-1",
    ) -> None:
        from pinecone import Pinecone

        self._pc = Pinecone(api_key=api_key)
        self._index_name = index_name
        self._namespace = namespace
        self._embed_model = embed_model
        self._rerank_model = rerank_model
        self._cloud = cloud
        self._region = region
        self._index: Any = None

    @property
    def index(self) -> Any:
        if self._index is None:
            self._index = self._pc.index(name=self._index_name)
        return self._index

    def ensure_index(self) -> bool:
        from pinecone import SchemaBuilder

        if self._pc.indexes.exists(self._index_name):
            return False
        schema = SchemaBuilder().add_string_field(TEXT_FIELD, embed={"model": self._embed_model}).build()
        # Blocks until the index is ready.
        self._pc.indexes.create(
            name=self._index_name,
            schema=schema,
            deployment={"deployment_type": "managed", "cloud": self._cloud, "region": self._region},
        )
        return True

    def upsert(self, records: Sequence[Mapping[str, Any]]) -> None:
        for start in range(0, len(records), UPSERT_BATCH):
            batch = [dict(r) for r in records[start : start + UPSERT_BATCH]]
            self.index.documents.upsert(namespace=self._namespace, documents=batch)

    def list_ids(self) -> set[str]:
        from pinecone import NotFoundError

        try:
            return {doc.id for doc in self.index.documents.list(namespace=self._namespace)}
        except NotFoundError:  # the namespace has never been written
            return set()

    def delete(self, ids: Iterable[str]) -> None:
        ids = sorted(ids)
        for start in range(0, len(ids), 1000):
            self.index.documents.delete(namespace=self._namespace, ids=ids[start : start + 1000])

    def search(self, query: str, *, top_k: int, filter: Mapping[str, Any] | None) -> list[Hit]:
        from pinecone import EmbedQuery

        response = self.index.documents.search(
            namespace=self._namespace,
            score_by=[EmbedQuery(field=TEXT_FIELD, query=query)],
            top_k=top_k,
            filter=dict(filter) if filter else None,
            include_fields=[TEXT_FIELD, *METADATA_FIELDS],
        )
        hits = []
        for match in response.matches:
            data = match.to_dict()
            text = data.pop(TEXT_FIELD, "")
            meta = {k: v for k, v in data.items() if k in METADATA_FIELDS}
            hits.append(Hit(id=match.id, score=float(match.score), text=text, metadata=meta))
        return hits

    def rerank(self, query: str, hits: Sequence[Hit], *, top_n: int) -> list[Hit]:
        if not hits:
            return []
        result = self._pc.inference.rerank(
            model=self._rerank_model,
            query=query,
            documents=[{"id": h.id, TEXT_FIELD: h.text} for h in hits],
            rank_fields=[TEXT_FIELD],
            top_n=min(top_n, len(hits)),
            return_documents=False,
            parameters={"truncate": "END"},
        )
        return [
            Hit(id=hits[r.index].id, score=float(r.score), text=hits[r.index].text, metadata=hits[r.index].metadata)
            for r in result.data
        ]


def pinecone_store_from_settings(settings: Any) -> PineconeStore:
    if settings.pinecone_api_key is None:
        raise RuntimeError("PINECONE_API_KEY is not set. Add it to .env (see .env.example).")
    return PineconeStore(
        api_key=settings.pinecone_api_key.get_secret_value(),
        index_name=settings.pinecone_index,
        namespace=settings.pinecone_namespace,
        embed_model=settings.embed_model,
        rerank_model=settings.rerank_model,
        cloud=settings.pinecone_cloud,
        region=settings.pinecone_region,
    )


def store_from_settings(settings: Any) -> VectorStore:
    """The store VECTOR_STORE selects: "local" (Chroma) or "pinecone"."""
    if settings.vector_store == "pinecone":
        return pinecone_store_from_settings(settings)
    from .local_store import local_store_from_settings

    return local_store_from_settings(settings)
