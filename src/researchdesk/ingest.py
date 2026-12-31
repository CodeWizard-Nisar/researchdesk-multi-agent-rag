"""Load the corpus into the vector store (local Chroma or Pinecone). Safe to re-run.

    uv run researchdesk-ingest              # create the index if needed, upsert, remove stale chunks
    uv run researchdesk-ingest --dry-run    # show what would change, without writing anything
    uv run researchdesk-ingest --search "refund window for Pro customers" --current-only

Chunk ids are deterministic (doc id + chunk number), so a re-run overwrites the same
records. Chunks that no longer exist (a document was shortened or deleted) are removed.
"""

import argparse
import logging
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .chunking import Chunk, chunk_corpus
from .config import get_settings
from .retrieval import Retriever, SearchFilter, format_hits
from .store import VectorStore, store_from_settings

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class IngestReport:
    index_created: bool
    upserted: int
    deleted: int
    documents: int


def ingest(store: VectorStore, chunks: list[Chunk]) -> IngestReport:
    created = store.ensure_index()
    existing = set() if created else store.list_ids()
    store.upsert([c.record() for c in chunks])
    stale = existing - {c.id for c in chunks}
    if stale:
        store.delete(stale)
    return IngestReport(
        index_created=created,
        upserted=len(chunks),
        deleted=len(stale),
        documents=len({c.metadata["doc_id"] for c in chunks}),
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Load the Halvora corpus into the vector store.")
    parser.add_argument("--corpus", type=Path, default=None, help="corpus folder (default: CORPUS_DIR or corpus)")
    parser.add_argument("--dry-run", action="store_true", help="chunk the corpus and print a summary only")
    parser.add_argument("--search", metavar="QUERY", help="run a test search instead of ingesting")
    parser.add_argument("--current-only", action="store_true", help="with --search: only documents in force today")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    settings = get_settings()
    corpus = args.corpus or Path(settings.corpus_dir)

    if args.search:
        retriever = Retriever(
            store_from_settings(settings),
            top_k=settings.search_top_k,
            top_n=settings.rerank_top_n,
            rerank_enabled=settings.rerank_enabled,
        )
        result = retriever.retrieve(args.search, SearchFilter(current_only=args.current_only))
        how = (
            "reranked"
            if result.reranked
            else f"similarity order{f' ({result.rerank_note})' if result.rerank_note else ''}"
        )
        print(f"{len(result.hits)} of {result.candidates} candidates, {how}:")
        print(format_hits(result.hits))
        return

    chunks = chunk_corpus(corpus, max_tokens=settings.chunk_max_tokens, today=date.today())
    docs = len({c.metadata["doc_id"] for c in chunks})
    if args.dry_run:
        current = sum(1 for c in chunks if c.metadata["is_current"])
        print(f"{docs} documents -> {len(chunks)} chunks ({current} current, {len(chunks) - current} superseded)")
        where = (
            f"Pinecone index {settings.pinecone_index!r}, namespace {settings.pinecone_namespace!r}"
            if settings.vector_store == "pinecone"
            else f"local Chroma store in {settings.chroma_dir}/"
        )
        print(f"would write to {where}")
        return

    started = time.perf_counter()
    report = ingest(store_from_settings(settings), chunks)
    took = time.perf_counter() - started
    if report.index_created:
        print(f"created the {settings.vector_store} index")
    print(
        f"upserted {report.upserted} chunks from {report.documents} documents, "
        f"removed {report.deleted} stale chunks, in {took:.1f}s"
    )
    if settings.vector_store == "pinecone":
        print("Pinecone applies writes in the background; searches may take a few seconds to see them.")


if __name__ == "__main__":
    main()
