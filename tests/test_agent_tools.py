"""Evidence ids, the answer and review schemas, and the custom tools. No network, no models."""

import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
from anthropic.lib.tools import ToolError
from pydantic import ValidationError

from researchdesk.agents.evidence import EvidenceLog
from researchdesk.agents.schemas import Claim, ClaimCheck, DraftAnswer, Review, draft_problems, review_problems
from researchdesk.agents.tools import (
    agent_tool_definitions,
    input_schema,
    mcp_tool,
    research_tools,
    review_tools,
    search_tool,
    submit_answer_tool,
)
from researchdesk.chunking import chunk_corpus, date_to_int
from researchdesk.ingest import ingest
from researchdesk.retrieval import Retriever
from researchdesk.store import Hit

from .fakes import FakeStore

CORPUS = Path(__file__).resolve().parents[1] / "corpus"


def hit(chunk_id: str, **metadata) -> Hit:
    return Hit(id=chunk_id, score=1.0, text=f"text of {chunk_id}", metadata=metadata)


# --- Evidence ------------------------------------------------------------------------


def test_sources_get_short_ids_and_keep_them():
    log = EvidenceLog()
    d1 = log.add_document(hit("refund-v2#01"))
    r1 = log.add_record("get_order_status", {"order_id": 1042}, '{"status": "delivered"}')
    d2 = log.add_document(hit("warranty#00"))
    again = log.add_document(hit("refund-v2#01"))
    same_call = log.add_record("get_order_status", {"order_id": 1042}, '{"status": "delivered"}')
    assert (d1.id, r1.id, d2.id) == ("D1", "R1", "D2")
    assert again.id == "D1" and same_call.id == "R1"
    assert len(log) == 3


def test_document_label_shows_version_date_and_status():
    log = EvidenceLog()
    source = log.add_document(
        hit(
            "refund-v1#02",
            title="Refund policy",
            version="1.0",
            effective_date=date_to_int(date(2025, 3, 1)),
            is_current=False,
            section="Refund window",
        )
    )
    assert source.render().startswith(
        "[D1] Refund policy, v1.0, effective 2025-03-01, superseded - section: Refund window\ntext of refund-v1#02"
    )


def test_select_returns_known_ids_once_in_order():
    log = EvidenceLog()
    log.add_document(hit("a"))
    log.add_record("get_sla", {"tier": "Pro"}, "{}")
    log.add_document(hit("b"))
    assert [s.id for s in log.select(["R1", "D2", "D1", "D2", "X9"])] == ["D1", "R1", "D2"]


# --- Schemas -------------------------------------------------------------------------


def evidence_with(*ids: str) -> EvidenceLog:
    log = EvidenceLog()
    for i in ids:
        if i.startswith("D"):
            log.add_document(hit(f"chunk-{i}"))
        else:
            log.add_record("get_sla", {"n": i}, "{}")
    return log


def test_draft_with_known_citations_passes():
    draft = DraftAnswer(
        answer="Pro customers have 30 days [D1, R1].", claims=[Claim(text="30 days", source_ids=["D1"])]
    )
    assert draft_problems(draft, evidence_with("D1", "R1")) == []


def test_draft_citing_an_unknown_source_is_rejected():
    draft = DraftAnswer(answer="30 days [D1][D7].", claims=[Claim(text="30 days", source_ids=["D1", "R4"])])
    problems = draft_problems(draft, evidence_with("D1"))
    assert problems == ["these source ids were not returned by any tool in this session: D7, R4"]


def test_draft_with_claims_but_no_citations_in_the_text_is_rejected():
    draft = DraftAnswer(answer="Pro customers have 30 days.", claims=[Claim(text="30 days", source_ids=["D1"])])
    assert "cites no sources" in draft_problems(draft, evidence_with("D1"))[0]


def test_a_claim_needs_a_source():
    with pytest.raises(ValidationError):
        Claim(text="30 days", source_ids=[])


def test_revise_needs_fixes_and_approve_needs_every_claim_supported():
    with pytest.raises(ValidationError, match="needs at least one fix"):
        Review(verdict="revise", checks=[], summary="wrong window")
    with pytest.raises(ValidationError, match="approve only when"):
        Review(verdict="approve", checks=[ClaimCheck(claim=1, verdict="unsupported")], summary="ok")


def test_review_must_check_every_claim_once():
    review = Review(verdict="approve", checks=[ClaimCheck(claim=1, verdict="supported")], summary="ok")
    assert review_problems(review, 1) == []
    assert review_problems(review, 2) == ["give exactly one check for each claim, numbered 1 to 2; got [1]"]


def test_input_schemas_have_no_references():
    for model in (DraftAnswer, Review):
        schema = json.dumps(input_schema(model))
        assert "$ref" not in schema and "$defs" not in schema
    assert input_schema(Review)["properties"]["checks"]["items"]["properties"]["verdict"]["enum"] == [
        "supported",
        "unsupported",
        "contradicted",
    ]


# --- Tools ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def retriever():
    store = FakeStore()
    ingest(store, chunk_corpus(CORPUS, today=date(2026, 12, 31)))
    return Retriever(store, top_k=20, top_n=3, rerank_enabled=False)


async def test_search_returns_passages_with_source_ids(retriever):
    log = EvidenceLog()
    tool = search_tool(retriever, log)
    text = await tool.call({"query": "refund window Pro customers", "current_only": True})
    assert text.startswith("[D1] ")
    assert "in force today" in text and "superseded" not in text
    assert len(log) == 3


async def test_search_rejects_a_bad_filter(retriever):
    tool = search_tool(retriever, EvidenceLog())
    with pytest.raises(ToolError, match="invalid_argument: department"):
        await tool.call({"query": "refunds", "department": ["marketing"]})


class FakeMcp:
    def __init__(self, result=None, error: Exception | None = None):
        self.result, self.error, self.calls = result, error, []

    async def call_tool(self, name, arguments):
        self.calls.append((name, arguments))
        if self.error:
            raise self.error
        return self.result


MCP_TOOL = SimpleNamespace(
    name="get_order_status",
    description="Look up one order.",
    input_schema={"type": "object", "properties": {"order_id": {"type": "integer"}}, "required": ["order_id"]},
)


async def test_mcp_result_is_recorded_as_a_record():
    log = EvidenceLog()
    client = FakeMcp(SimpleNamespace(is_error=False, structured_content={"status": "delivered"}, content=[]))
    text = await mcp_tool(MCP_TOOL, client, log).call({"order_id": 1042})
    assert client.calls == [("get_order_status", {"order_id": 1042})]
    assert text.startswith('[R1] get_order_status {"order_id": 1042}\n{\n  "status": "delivered"\n}')


async def test_mcp_tool_error_comes_back_as_a_tool_error():
    result = SimpleNamespace(is_error=True, structured_content=None, content=[SimpleNamespace(text="order_not_found")])
    log = EvidenceLog()
    with pytest.raises(ToolError, match="order_not_found"):
        await mcp_tool(MCP_TOOL, FakeMcp(result), log).call({"order_id": 9})
    assert len(log) == 0


async def test_unreachable_mcp_server_is_a_tool_error():
    with pytest.raises(ToolError, match="unavailable"):
        await mcp_tool(MCP_TOOL, FakeMcp(error=ConnectionError("refused")), EvidenceLog()).call({"order_id": 1})


async def test_submit_answer_rejects_unknown_sources_then_accepts():
    log = evidence_with("D1")
    drafts: list[DraftAnswer] = []
    tool = submit_answer_tool(log, drafts.append)
    bad = {"answer": "30 days [D2].", "claims": [{"text": "30 days", "source_ids": ["D2"]}]}
    with pytest.raises(ToolError, match="D2"):
        await tool.call(bad)
    assert drafts == []
    good = {"answer": "30 days [D1].", "claims": [{"text": "30 days", "source_ids": ["D1"]}]}
    assert await tool.call(good) == "Answer received. Your turn is done."
    assert drafts[0].claims[0].source_ids == ["D1"]


def test_agent_definitions_match_the_runnable_tools():
    tools = research_tools(retriever=None, mcp=None, mcp_tools=[MCP_TOOL], evidence=EvidenceLog(), on_submit=print)
    definitions = agent_tool_definitions(tools)
    assert [d["name"] for d in definitions] == ["search_documents", "get_order_status", "submit_answer"]
    for d, t in zip(definitions, tools, strict=True):
        assert d["type"] == "custom"
        assert d["permission_policy"] == {"type": "always_allow"}
        assert d["input_schema"] == t.input_schema
    assert "query" in definitions[0]["input_schema"]["required"]
    review = agent_tool_definitions(review_tools(claim_count=lambda: 0, on_submit=print))
    assert [d["name"] for d in review] == ["submit_review"]
