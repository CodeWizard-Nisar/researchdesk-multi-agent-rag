from datetime import date
from pathlib import Path

import pytest

from researchdesk.chunking import (
    METADATA_FIELDS,
    SourceDoc,
    chunk_corpus,
    chunk_doc,
    current_doc_ids,
    date_to_int,
    estimate_tokens,
    int_to_date,
    load_corpus,
    split_sections,
)

CORPUS = Path(__file__).resolve().parents[1] / "corpus"
AFTER_V2 = date(2026, 12, 31)
BEFORE_V2 = date(2026, 6, 30)


def make_doc(body: str, **overrides) -> SourceDoc:
    fields = dict(
        id="doc",
        title="Test Doc",
        family="doc",
        department="hr",
        doc_type="policy",
        product="none",
        effective_date=date(2026, 1, 1),
        version="1.0",
        confidentiality="internal",
        body=body,
        path=Path("doc.md"),
    )
    fields.update(overrides)
    return SourceDoc(**fields)


@pytest.fixture(scope="module")
def chunks():
    return chunk_corpus(CORPUS, max_tokens=400, today=AFTER_V2)


def test_date_round_trip():
    assert date_to_int(date(2026, 7, 1)) == 20260701
    assert int_to_date(20260701) == date(2026, 7, 1)


def test_split_sections_joins_intro_to_first_section():
    body = "Intro line.\n\n## First\n\nAlpha.\n\n## Second\n\nBeta.\n"
    assert split_sections(body) == [("First", "Intro line.\n\nAlpha."), ("Second", "Beta.")]


def test_split_sections_without_headings():
    assert split_sections("Just text.\n") == [("Overview", "Just text.")]
    assert split_sections("") == []


def test_small_sections_are_packed_into_one_chunk():
    doc = make_doc("## A\n\nOne.\n\n## B\n\nTwo.\n")
    [chunk] = chunk_doc(doc)
    assert "## A\n\nOne." in chunk.text and "## B\n\nTwo." in chunk.text
    assert chunk.text.startswith("Test Doc (version 1.0, effective 2026-01-01)\n\n")
    assert chunk.metadata["section"] == "A; B"


def test_long_sections_are_split_at_paragraphs_and_stay_under_budget():
    paragraphs = "\n\n".join(f"Paragraph {i}. " + "word " * 60 for i in range(12))
    doc = make_doc(f"## Long\n\n{paragraphs}\n\n## Short\n\nEnd.\n")
    out = chunk_doc(doc, max_tokens=200)
    assert len(out) > 3
    assert all(estimate_tokens(c.text) <= 200 for c in out)
    assert "## Long (continued)" in out[1].text
    # Every paragraph survives exactly once.
    joined = "\n".join(c.text for c in out)
    assert all(joined.count(f"Paragraph {i}. ") == 1 for i in range(12))
    assert [c.id for c in out] == [f"doc#{i:02d}" for i in range(len(out))]


def test_current_doc_ids_picks_newest_version_in_force():
    old = make_doc("x", id="p-v1", family="p", effective_date=date(2025, 3, 1))
    new = make_doc("x", id="p-v2", family="p", effective_date=date(2026, 7, 1))
    future = make_doc("x", id="p-v3", family="p", effective_date=date(2027, 1, 1))
    other = make_doc("x", id="q", family="q")
    assert current_doc_ids([old, new, future, other], AFTER_V2) == {"p-v2", "q"}
    assert current_doc_ids([old, new, future, other], BEFORE_V2) == {"p-v1", "q"}


def test_corpus_chunks_are_sized_and_unique(chunks):
    assert len({c.id for c in chunks}) == len(chunks)
    assert all(estimate_tokens(c.text) <= 400 for c in chunks)
    assert len({c.metadata["doc_id"] for c in chunks}) == 40


def test_records_have_the_shape_pinecone_expects(chunks):
    for c in chunks:
        r = c.record()
        assert r["_id"] == c.id and r["chunk_text"] == c.text
        assert set(r) == {"_id", "chunk_text", *METADATA_FIELDS}
        # Pinecone metadata: strings, numbers and booleans only; no nulls, no nested objects.
        assert all(isinstance(v, str | int | bool) for v in r.values())
        assert all(not k.startswith(("_", "$")) for k in r if k != "_id")
        assert isinstance(r["effective_date"], int)


def test_only_the_newer_refund_policy_is_current(chunks):
    refund = {c.metadata["doc_id"]: c.metadata["is_current"] for c in chunks if c.metadata["family"] == "refund-policy"}
    assert refund == {"refund-policy-v1": False, "refund-policy-v2": True}


def test_before_the_switch_date_the_old_policy_is_current():
    out = chunk_corpus(CORPUS, today=BEFORE_V2)
    refund = {c.metadata["doc_id"]: c.metadata["is_current"] for c in out if c.metadata["family"] == "refund-policy"}
    assert refund == {"refund-policy-v1": True, "refund-policy-v2": False}


def test_chunking_is_deterministic():
    a = chunk_corpus(CORPUS, today=AFTER_V2)
    b = chunk_corpus(CORPUS, today=AFTER_V2)
    assert [(c.id, c.text) for c in a] == [(c.id, c.text) for c in b]


def test_load_corpus_needs_files(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_corpus(tmp_path)


def test_missing_front_matter_is_an_error(tmp_path):
    (tmp_path / "bad.md").write_text("# No front matter\n", encoding="utf-8")
    with pytest.raises(ValueError, match="front matter"):
        load_corpus(tmp_path)
