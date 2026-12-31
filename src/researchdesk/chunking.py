"""Read corpus files and split them into chunks for the vector index.

Chunks follow the document's "## " headings: consecutive sections are packed together up to
the token budget (about 400), and a section longer than that is split at paragraph breaks.
Every chunk starts with the document title, version and date, and keeps its "## " headings,
so it still makes sense on its own, to the embedding model and to the agents.
"""

import math
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml

# Fields stored with every chunk. The vector index filters on these.
METADATA_FIELDS: tuple[str, ...] = (
    "doc_id",
    "title",
    "family",
    "department",
    "doc_type",
    "product",
    "effective_date",
    "version",
    "confidentiality",
    "is_current",
    "section",
    "chunk_index",
)

_FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)


def estimate_tokens(text: str) -> int:
    """About 4 characters per token for English prose. Good enough for sizing chunks."""
    return math.ceil(len(text) / 4)


def date_to_int(d: date) -> int:
    """2026-07-01 -> 20260701. Pinecone range filters ($gte, $lt) only work on numbers."""
    return d.year * 10000 + d.month * 100 + d.day


def int_to_date(n: int) -> date:
    n = int(n)
    return date(n // 10000, n // 100 % 100, n % 100)


@dataclass(frozen=True)
class SourceDoc:
    id: str
    title: str
    family: str
    department: str
    doc_type: str
    product: str
    effective_date: date
    version: str
    confidentiality: str
    body: str  # markdown after the "# title" line
    path: Path


@dataclass(frozen=True)
class Chunk:
    id: str
    text: str
    metadata: dict[str, str | int | bool] = field(default_factory=dict)

    def record(self) -> dict[str, str | int | bool]:
        """The document as Pinecone stores it: id, the embedded text field and flat metadata."""
        return {"_id": self.id, "chunk_text": self.text, **self.metadata}


def parse_doc(path: Path) -> SourceDoc:
    raw = path.read_text(encoding="utf-8")
    match = _FRONT_MATTER.match(raw)
    if not match:
        raise ValueError(f"{path.name}: missing front matter")
    meta = yaml.safe_load(match.group(1))
    body = raw[match.end() :].lstrip("\n")
    # Drop the "# Title" line; the title comes from front matter.
    if body.startswith("# "):
        body = body.split("\n", 1)[1] if "\n" in body else ""
    effective = meta["effective_date"]
    if isinstance(effective, str):
        effective = date.fromisoformat(effective)
    return SourceDoc(
        id=str(meta["id"]),
        title=str(meta["title"]),
        family=str(meta.get("family") or meta["id"]),
        department=str(meta["department"]),
        doc_type=str(meta["doc_type"]),
        product=str(meta.get("product") or "none"),
        effective_date=effective,
        version=str(meta["version"]),
        confidentiality=str(meta["confidentiality"]),
        body=body.strip() + "\n",
        path=path,
    )


def load_corpus(corpus_dir: Path) -> list[SourceDoc]:
    docs = [parse_doc(p) for p in sorted(corpus_dir.glob("*.md"))]
    if not docs:
        raise FileNotFoundError(f"no .md files in {corpus_dir}; run `uv run researchdesk-corpus` first")
    return docs


def current_doc_ids(docs: list[SourceDoc], today: date) -> set[str]:
    """In each family, the version with the latest effective date that is not in the future."""
    newest: dict[str, SourceDoc] = {}
    for d in docs:
        if d.effective_date > today:
            continue
        best = newest.get(d.family)
        if best is None or d.effective_date > best.effective_date:
            newest[d.family] = d
    return {d.id for d in newest.values()}


def split_sections(body: str) -> list[tuple[str, str]]:
    """[(heading, text)] for each "## " section. Text before the first heading joins the first section."""
    sections: list[tuple[str, list[str]]] = []
    intro: list[str] = []
    for line in body.splitlines():
        if line.startswith("## "):
            sections.append((line[3:].strip(), []))
        elif sections:
            sections[-1][1].append(line)
        else:
            intro.append(line)
    intro_text = "\n".join(intro).strip()
    if not sections:
        return [("Overview", intro_text)] if intro_text else []
    out = [(h, "\n".join(lines).strip()) for h, lines in sections]
    if intro_text:
        first_heading, first_text = out[0]
        out[0] = (first_heading, f"{intro_text}\n\n{first_text}".strip())
    return [(h, t) for h, t in out if t]


def _split_paragraphs(text: str, budget: int) -> list[str]:
    """Pack paragraphs into pieces of at most `budget` tokens. A single huge paragraph stays whole."""
    pieces: list[str] = []
    current: list[str] = []
    for para in (p.strip() for p in re.split(r"\n\s*\n", text)):
        if not para:
            continue
        candidate = "\n\n".join([*current, para])
        if current and estimate_tokens(candidate) > budget:
            pieces.append("\n\n".join(current))
            current = [para]
        else:
            current.append(para)
    if current:
        pieces.append("\n\n".join(current))
    return pieces


def _section_blocks(doc: SourceDoc, budget: int) -> list[tuple[str, str]]:
    """[(heading, markdown block)]. A section over budget is cut at paragraph breaks into several blocks."""
    blocks: list[tuple[str, str]] = []
    for heading, text in split_sections(doc.body):
        pieces = _split_paragraphs(text, budget - estimate_tokens(f"## {heading} (continued)\n\n"))
        for i, piece in enumerate(pieces):
            title = heading if i == 0 else f"{heading} (continued)"
            blocks.append((heading, f"## {title}\n\n{piece}"))
    return blocks


def chunk_doc(doc: SourceDoc, *, max_tokens: int = 400, is_current: bool = True) -> list[Chunk]:
    """Pack consecutive sections into chunks of up to max_tokens, keeping each "## " heading."""
    header = f"{doc.title} (version {doc.version}, effective {doc.effective_date.isoformat()})\n\n"
    budget = max(80, max_tokens - estimate_tokens(header))

    groups: list[list[tuple[str, str]]] = []
    for heading, block in _section_blocks(doc, budget):
        if groups:
            candidate = "\n\n".join([b for _, b in groups[-1]] + [block])
            if estimate_tokens(candidate) <= budget:
                groups[-1].append((heading, block))
                continue
        groups.append([(heading, block)])

    chunks: list[Chunk] = []
    for index, group in enumerate(groups):
        headings = list(dict.fromkeys(h for h, _ in group))
        chunks.append(
            Chunk(
                id=f"{doc.id}#{index:02d}",
                text=header + "\n\n".join(b for _, b in group),
                metadata={
                    "doc_id": doc.id,
                    "title": doc.title,
                    "family": doc.family,
                    "department": doc.department,
                    "doc_type": doc.doc_type,
                    "product": doc.product,
                    "effective_date": date_to_int(doc.effective_date),
                    "version": doc.version,
                    "confidentiality": doc.confidentiality,
                    "is_current": is_current,
                    "section": "; ".join(headings),
                    "chunk_index": index,
                },
            )
        )
    return chunks


def chunk_corpus(corpus_dir: Path, *, max_tokens: int = 400, today: date | None = None) -> list[Chunk]:
    docs = load_corpus(corpus_dir)
    current = current_doc_ids(docs, today or date.today())
    chunks: list[Chunk] = []
    for d in docs:
        chunks.extend(chunk_doc(d, max_tokens=max_tokens, is_current=d.id in current))
    return chunks
