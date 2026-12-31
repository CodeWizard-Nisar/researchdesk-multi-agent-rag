"""An in-memory VectorStore for tests. Scores by word overlap and applies Pinecone-style filters."""

import re
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from researchdesk.store import TEXT_FIELD, Hit

_WORD = re.compile(r"[a-z0-9]+")


def _words(text: str) -> set[str]:
    return set(_WORD.findall(text.lower()))


def matches_filter(record: Mapping[str, Any], f: Mapping[str, Any] | None) -> bool:
    """The subset of Pinecone's filter language that SearchFilter produces."""
    if not f:
        return True
    if "$and" in f:
        return all(matches_filter(record, sub) for sub in f["$and"])
    if "$or" in f:
        return any(matches_filter(record, sub) for sub in f["$or"])
    for field, cond in f.items():
        value = record.get(field)
        for op, arg in cond.items():
            ok = {
                "$eq": lambda v, a: v == a,
                "$ne": lambda v, a: v != a,
                "$in": lambda v, a: v in a,
                "$nin": lambda v, a: v not in a,
                "$gt": lambda v, a: v is not None and v > a,
                "$gte": lambda v, a: v is not None and v >= a,
                "$lt": lambda v, a: v is not None and v < a,
                "$lte": lambda v, a: v is not None and v <= a,
            }[op](value, arg)
            if not ok:
                return False
    return True


class FakeStore:
    def __init__(self, *, index_exists: bool = False, rerank_error: Exception | None = None) -> None:
        self.index_exists = index_exists
        self.records: dict[str, dict[str, Any]] = {}
        self.rerank_error = rerank_error
        self.calls: list[tuple[str, Any]] = []

    def ensure_index(self) -> bool:
        self.calls.append(("ensure_index", None))
        if self.index_exists:
            return False
        self.index_exists = True
        return True

    def upsert(self, records: Sequence[Mapping[str, Any]]) -> None:
        self.calls.append(("upsert", len(records)))
        for r in records:
            self.records[r["_id"]] = dict(r)

    def list_ids(self) -> set[str]:
        self.calls.append(("list_ids", None))
        return set(self.records)

    def delete(self, ids: Iterable[str]) -> None:
        ids = set(ids)
        self.calls.append(("delete", ids))
        for i in ids:
            self.records.pop(i, None)

    def _score(self, query: str, text: str) -> float:
        q = _words(query)
        return len(q & _words(text)) / (len(q) or 1)

    def search(self, query: str, *, top_k: int, filter: Mapping[str, Any] | None) -> list[Hit]:
        self.calls.append(("search", {"query": query, "top_k": top_k, "filter": filter}))
        hits = [
            Hit(
                id=rid,
                score=self._score(query, r[TEXT_FIELD]),
                text=r[TEXT_FIELD],
                metadata={k: v for k, v in r.items() if k not in ("_id", TEXT_FIELD)},
            )
            for rid, r in self.records.items()
            if matches_filter(r, filter)
        ]
        hits.sort(key=lambda h: (-h.score, h.id))
        return hits[:top_k]

    def rerank(self, query: str, hits: Sequence[Hit], *, top_n: int) -> list[Hit]:
        self.calls.append(("rerank", {"query": query, "n": len(hits), "top_n": top_n}))
        if self.rerank_error:
            raise self.rerank_error
        # A "smarter" ranking than search: prefer current documents, then word overlap.
        ranked = sorted(hits, key=lambda h: (not h.metadata.get("is_current", False), -h.score, h.id))
        return [
            Hit(id=h.id, score=round(0.99 - i * 0.1, 2), text=h.text, metadata=h.metadata)
            for i, h in enumerate(ranked[:top_n])
        ]
