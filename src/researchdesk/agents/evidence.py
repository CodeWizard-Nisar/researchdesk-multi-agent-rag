"""Everything the Research agent saw in one question, with short source ids it can cite.

Documents get D1, D2, ... and live records get R1, R2, ... The ids are what the answer cites
and what the QA Reviewer checks: the reviewer is given the full text behind each cited id.
"""

import json
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

from ..chunking import int_to_date
from ..store import Hit


@dataclass(frozen=True)
class Source:
    id: str
    kind: Literal["document", "record"]
    label: str
    text: str
    # The chunk id, or the tool call, behind this source.
    ref: str
    metadata: dict[str, Any] = field(default_factory=dict)

    def render(self) -> str:
        return f"[{self.id}] {self.label}\n{self.text.strip()}"


def _as_date(value: Any) -> date | None:
    if isinstance(value, date):
        return value
    if isinstance(value, int):
        return int_to_date(value)
    if isinstance(value, str) and value:
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    return None


def document_label(metadata: dict[str, Any]) -> str:
    """Title, version, effective date and whether it is in force, so version mix-ups are visible."""
    parts = [str(metadata.get("title") or metadata.get("doc_id") or "Untitled")]
    if metadata.get("version"):
        parts.append(f"v{metadata['version']}")
    effective = _as_date(metadata.get("effective_date"))
    if effective:
        parts.append(f"effective {effective.isoformat()}")
    if "is_current" in metadata:
        parts.append("in force today" if metadata["is_current"] else "superseded")
    label = ", ".join(parts)
    if metadata.get("section"):
        label += f" - section: {metadata['section']}"
    return label


def call_signature(tool: str, args: dict[str, Any]) -> str:
    return f"{tool} {json.dumps(args, sort_keys=True, default=str)}"


class EvidenceLog:
    def __init__(self) -> None:
        self._sources: dict[str, Source] = {}
        self._by_ref: dict[str, str] = {}
        self._counts = {"document": 0, "record": 0}

    def _add(self, kind: Literal["document", "record"], ref: str, label: str, text: str, metadata: dict) -> Source:
        if ref in self._by_ref:
            return self._sources[self._by_ref[ref]]
        self._counts[kind] += 1
        source_id = f"{'D' if kind == 'document' else 'R'}{self._counts[kind]}"
        source = Source(id=source_id, kind=kind, label=label, text=text, ref=ref, metadata=metadata)
        self._sources[source_id] = source
        self._by_ref[ref] = source_id
        return source

    def add_document(self, hit: Hit) -> Source:
        """A search hit. The same chunk found twice keeps its first id."""
        return self._add("document", hit.id, document_label(hit.metadata), hit.text, dict(hit.metadata))

    def add_record(self, tool: str, args: dict[str, Any], payload: str) -> Source:
        """A live record. The same call with the same arguments keeps its first id."""
        signature = call_signature(tool, args)
        return self._add("record", signature, signature, payload, {"tool": tool, "args": args})

    def __contains__(self, source_id: object) -> bool:
        return source_id in self._sources

    def __len__(self) -> int:
        return len(self._sources)

    def get(self, source_id: str) -> Source:
        return self._sources[source_id]

    def select(self, ids: list[str]) -> list[Source]:
        """The sources with these ids, once each, in id order (documents first)."""
        wanted = {i for i in ids if i in self._sources}
        return [s for s in self._sources.values() if s.id in wanted]
