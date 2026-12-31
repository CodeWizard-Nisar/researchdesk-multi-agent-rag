import re
from collections import Counter
from pathlib import Path

import pytest

from researchdesk.chunking import load_corpus
from researchdesk.corpus.company import PRODUCTS, REFUND_V2_EFFECTIVE, TIERS
from researchdesk.corpus.documents import DEPARTMENTS, DOC_TYPES
from researchdesk.corpus.generate import EXPECTED_DOCS, build_corpus, out_of_date, render, write_corpus

CORPUS = Path(__file__).resolve().parents[1] / "corpus"


@pytest.fixture(scope="module")
def docs():
    return build_corpus()


def test_builds_forty_unique_documents(docs):
    assert len(docs) == EXPECTED_DOCS == 40
    assert len({d.id for d in docs}) == 40


def test_metadata_values_are_valid(docs):
    skus = {p.sku for p in PRODUCTS}
    for d in docs:
        assert d.department in DEPARTMENTS
        assert d.doc_type in DOC_TYPES
        assert d.confidentiality in ("public", "internal")
        assert d.product == "none" or d.product in skus
        assert re.fullmatch(r"[a-z0-9-]+", d.id)
        assert d.body.strip()


def test_covers_the_document_types_the_brief_asks_for(docs):
    types = Counter(d.doc_type for d in docs)
    assert types["spec"] == 10
    assert types["playbook"] >= 5
    assert types["release_notes"] >= 5
    departments = {d.department for d in docs}
    assert {"hr", "customer_support", "product"} <= departments
    assert {d.product for d in docs if d.doc_type == "spec"} == {p.sku for p in PRODUCTS}


def test_two_refund_policy_versions_with_different_dates(docs):
    refund = sorted((d for d in docs if d.family_id == "refund-policy"), key=lambda d: d.effective_date)
    assert [d.version for d in refund] == ["1.0", "2.0"]
    assert refund[0].effective_date < refund[1].effective_date == REFUND_V2_EFFECTIVE
    # The versions disagree on the Pro refund window, which is what makes the date filter matter.
    assert "14 days" in refund[0].body
    pro = next(t for t in TIERS if t.name == "Pro")
    assert f"| Pro | {pro.refund_window_days} |" in refund[1].body


def test_spec_prices_match_the_company_data(docs):
    for p in PRODUCTS:
        spec = next(d for d in docs if d.doc_type == "spec" and d.product == p.sku)
        assert f"${p.price_usd:,.2f}" in spec.body
        assert f"{p.warranty_months} months" in spec.body


def test_nothing_says_what_the_ceo_earns(docs):
    # The demo asks for the CEO's salary; the right answer is "not in the sources".
    text = " ".join(d.body for d in docs).lower()
    assert re.search(r"\bceo\b|chief executive|executive pay|compensation", text) is None


def test_render_has_front_matter_and_title(docs):
    out = render(docs[0])
    assert out.startswith("---\nid: ")
    assert f"\n---\n\n# {docs[0].title}\n" in out


def test_committed_corpus_is_up_to_date():
    assert out_of_date(CORPUS) == [], "run `uv run researchdesk-corpus` and commit the result"


def test_write_corpus_removes_stale_files(tmp_path):
    (tmp_path / "old-doc.md").write_text("stale", encoding="utf-8")
    written = write_corpus(tmp_path)
    assert len(written) == 40
    assert not (tmp_path / "old-doc.md").exists()
    assert out_of_date(tmp_path) == []


def test_written_files_parse_back(tmp_path):
    write_corpus(tmp_path)
    parsed = {d.id: d for d in load_corpus(tmp_path)}
    built = {d.id: d for d in build_corpus()}
    assert parsed.keys() == built.keys()
    v2 = parsed["refund-policy-v2"]
    assert v2.family == "refund-policy"
    assert v2.effective_date == REFUND_V2_EFFECTIVE
    assert v2.version == "2.0"
    assert not v2.body.startswith("# ")
