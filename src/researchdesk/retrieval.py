"""Retrieve: filtered vector search (top 20), then rerank to the best 5.

The filter is a typed model rather than a raw Pinecone dict, so the Research agent can
fill it in from a JSON schema and we control exactly which operators reach the index.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field

from .chunking import date_to_int
from .store import Hit, VectorStore

log = logging.getLogger(__name__)

Department = Literal["hr", "customer_support", "legal", "product", "it"]
DocType = Literal["policy", "guide", "spec", "playbook", "release_notes"]
Confidentiality = Literal["public", "internal"]


class SearchFilter(BaseModel):
    """Metadata filter for a search. Empty lists and None mean "no restriction"."""

    department: list[Department] = Field(default_factory=list)
    doc_type: list[DocType] = Field(default_factory=list)
    product: list[str] = Field(default_factory=list, description="Product SKUs such as HV-620.")
    confidentiality: list[Confidentiality] = Field(default_factory=list)
    current_only: bool = Field(
        default=False,
        description="Only the version of each document that is in force today (e.g. the newest refund policy).",
    )
    effective_on_or_before: date | None = Field(
        default=None,
        description="Only documents that took effect on or before this date, e.g. the policy that applied on a delivery date.",
    )
    effective_on_or_after: date | None = None

    def to_pinecone(self) -> dict[str, Any] | None:
        clauses: list[dict[str, Any]] = []
        for name in ("department", "doc_type", "product", "confidentiality"):
            values = getattr(self, name)
            if values:
                clauses.append({name: {"$in": list(values)}})
        if self.current_only:
            clauses.append({"is_current": {"$eq": True}})
        if self.effective_on_or_before:
            clauses.append({"effective_date": {"$lte": date_to_int(self.effective_on_or_before)}})
        if self.effective_on_or_after:
            clauses.append({"effective_date": {"$gte": date_to_int(self.effective_on_or_after)}})
        if not clauses:
            return None
        return clauses[0] if len(clauses) == 1 else {"$and": clauses}


@dataclass(frozen=True)
class RetrievalResult:
    query: str
    filter: SearchFilter
    candidates: int  # hits before reranking
    hits: list[Hit]
    reranked: bool
    # Why rerank was skipped, when it was enabled but did not run ("monthly limit reached", ...).
    rerank_note: str | None = None


class Retriever:
    def __init__(self, store: VectorStore, *, top_k: int = 20, top_n: int = 5, rerank_enabled: bool = True) -> None:
        self.store = store
        self.top_k = top_k
        self.top_n = top_n
        self.rerank_enabled = rerank_enabled

    def retrieve(self, query: str, search_filter: SearchFilter | None = None) -> RetrievalResult:
        query = query.strip()
        if not query:
            raise ValueError("query is empty")
        f = search_filter or SearchFilter()
        candidates = self.store.search(query, top_k=self.top_k, filter=f.to_pinecone())

        if not candidates:
            return RetrievalResult(query=query, filter=f, candidates=0, hits=[], reranked=False)
        if not self.rerank_enabled:
            return RetrievalResult(
                query=query, filter=f, candidates=len(candidates), hits=list(candidates[: self.top_n]), reranked=False
            )

        try:
            ranked = self.store.rerank(query, candidates, top_n=self.top_n)
        except Exception as exc:  # rerank is an optimisation; never fail the search because of it
            note = _rerank_failure_note(exc)
            log.warning("rerank skipped, using similarity order: %s", note)
            return RetrievalResult(
                query=query,
                filter=f,
                candidates=len(candidates),
                hits=list(candidates[: self.top_n]),
                reranked=False,
                rerank_note=note,
            )
        return RetrievalResult(query=query, filter=f, candidates=len(candidates), hits=ranked, reranked=True)


def _rerank_failure_note(exc: Exception) -> str:
    reason = str(getattr(exc, "reason", "") or "")
    status = getattr(exc, "status_code", None)
    if "MONTHLY_LIMIT" in reason.upper() or "MONTHLY_LIMIT" in str(exc).upper():
        return "monthly rerank limit reached"
    if status == 429:
        return "rerank rate limited"
    return f"rerank failed: {type(exc).__name__}"


def format_hits(hits: Sequence[Hit]) -> str:
    """A readable listing for the CLI and logs."""
    lines = []
    for i, h in enumerate(hits, 1):
        m = h.metadata
        lines.append(
            f"{i}. [{h.score:.3f}] {h.id}  {m.get('title', '')} v{m.get('version', '')}"
            f" ({m.get('effective_date', '')}, {'current' if m.get('is_current') else 'superseded'})"
        )
    return "\n".join(lines)
