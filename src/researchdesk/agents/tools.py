"""The custom tools the agents call. This app runs them and sends the results back to the session.

Anthropic runs the agent loop but cannot reach this machine, so the vector store and the MCP
server on localhost are exposed as custom tools. The agents' tool definitions are built from the
same objects (`agent_tool_definitions`), so what the agent sees always matches what runs here.

All of them are read-only lookups or the agents' own submissions, so they run without asking:
`always_allow`. If you add a tool that changes anything, give it `always_ask` and approve its
calls in `session.py`.
"""

import asyncio
import json
import weakref
from collections.abc import Callable, Sequence
from typing import Any, Protocol

from anthropic.lib.tools import BetaAsyncFunctionTool, ToolError, beta_async_tool
from pydantic import BaseModel, Field, ValidationError

from ..retrieval import Retriever, SearchFilter
from .evidence import EvidenceLog
from .schemas import DraftAnswer, Review, draft_problems, review_problems

PERMISSION_POLICY = {"type": "always_allow"}


class SearchInput(SearchFilter):
    query: str = Field(min_length=1, description="What to look for, in natural language.")


SEARCH_DESCRIPTION = """\
Search Halvora's documents: policies and guides, product specifications, firmware release notes and support \
playbooks. Returns the best matching passages, each with a source id (D1, D2, ...) and its document's title, \
version, effective date and whether it is in force today. Filters are optional; combine them to narrow the \
search, e.g. current_only for today's rules, or effective_on_or_before a delivery date for the rules that \
applied then."""

SUBMIT_ANSWER_DESCRIPTION = """\
Submit your answer. This is the only way it reaches the person who asked. Call it once, when you are done; \
it returns an error if a cited source id is unknown or the answer text has no citations."""

SUBMIT_REVIEW_DESCRIPTION = """\
Submit your review of the draft: a verdict, one check per claim, and with revise the fixes to make. Call it \
once; it returns an error if a check is missing or the verdict contradicts the checks."""


class McpClient(Protocol):
    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any: ...


def input_schema(model: type[BaseModel]) -> dict[str, Any]:
    """The model's JSON schema with nested models written out in place, so it has no $ref to resolve."""
    schema = model.model_json_schema()
    defs = schema.pop("$defs", {})

    def inline(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                return inline(defs[node["$ref"].rsplit("/", 1)[-1]])
            return {k: inline(v) for k, v in node.items()}
        if isinstance(node, list):
            return [inline(v) for v in node]
        return node

    return inline(schema)


def _invalid(e: ValidationError) -> ToolError:
    details = "; ".join(f"{'.'.join(map(str, err['loc'])) or 'input'}: {err['msg']}" for err in e.errors())
    return ToolError(f"invalid_argument: {details}")


# The local store embeds on the CPU and Chroma is not built for concurrent use, so one search at a time
# per retriever, across every question that uses it (the web API runs several at once).
_SEARCH_LOCKS: "weakref.WeakKeyDictionary[Retriever, asyncio.Lock]" = weakref.WeakKeyDictionary()


def search_tool(retriever: Retriever | None, evidence: EvidenceLog) -> BetaAsyncFunctionTool:
    lock = _SEARCH_LOCKS.setdefault(retriever, asyncio.Lock()) if retriever is not None else asyncio.Lock()

    async def search_documents(**kwargs: Any) -> str:
        if retriever is None:
            raise ToolError("unavailable: document search is not configured")
        try:
            params = SearchInput.model_validate(kwargs)
        except ValidationError as e:
            raise _invalid(e) from e
        search_filter = SearchFilter.model_validate(params.model_dump(exclude={"query"}))
        async with lock:
            result = await asyncio.to_thread(retriever.retrieve, params.query, search_filter)
        if not result.hits:
            return "No documents matched. Try other words or a looser filter."
        return "\n\n".join(evidence.add_document(hit).render() for hit in result.hits)

    return beta_async_tool(
        search_documents,
        name="search_documents",
        description=SEARCH_DESCRIPTION,
        input_schema=input_schema(SearchInput),
    )


def _result_text(result: Any) -> str:
    return "\n".join(getattr(block, "text", "") for block in (result.content or [])).strip()


def mcp_tool(tool: Any, client: McpClient | None, evidence: EvidenceLog) -> BetaAsyncFunctionTool:
    """Forward one MCP tool. Its result is recorded as evidence and comes back with a source id."""
    name = tool.name

    async def call(**kwargs: Any) -> str:
        if client is None:
            raise ToolError("unavailable: the internal API is not configured")
        try:
            result = await client.call_tool(name, kwargs)
        except Exception as e:
            raise ToolError(f"unavailable: the MCP server could not be reached ({type(e).__name__})") from e
        if result.is_error:
            raise ToolError(_result_text(result) or f"{name} failed")
        structured = result.structured_content
        payload = json.dumps(structured, indent=2, default=str) if structured is not None else _result_text(result)
        return evidence.add_record(name, kwargs, payload).render()

    return beta_async_tool(call, name=name, description=tool.description or name, input_schema=tool.input_schema)


def submit_answer_tool(evidence: EvidenceLog, on_submit: Callable[[DraftAnswer], None]) -> BetaAsyncFunctionTool:
    async def submit_answer(**kwargs: Any) -> str:
        try:
            draft = DraftAnswer.model_validate(kwargs)
        except ValidationError as e:
            raise _invalid(e) from e
        problems = draft_problems(draft, evidence)
        if problems:
            raise ToolError("Not accepted: " + "; ".join(problems) + ". Fix this and call submit_answer again.")
        on_submit(draft)
        return "Answer received. Your turn is done."

    return beta_async_tool(
        submit_answer,
        name="submit_answer",
        description=SUBMIT_ANSWER_DESCRIPTION,
        input_schema=input_schema(DraftAnswer),
    )


def submit_review_tool(claim_count: Callable[[], int], on_submit: Callable[[Review], None]) -> BetaAsyncFunctionTool:
    async def submit_review(**kwargs: Any) -> str:
        try:
            review = Review.model_validate(kwargs)
        except ValidationError as e:
            raise _invalid(e) from e
        problems = review_problems(review, claim_count())
        if problems:
            raise ToolError("Not accepted: " + "; ".join(problems) + ". Fix this and call submit_review again.")
        on_submit(review)
        return "Review received. Your turn is done."

    return beta_async_tool(
        submit_review, name="submit_review", description=SUBMIT_REVIEW_DESCRIPTION, input_schema=input_schema(Review)
    )


def research_tools(
    *,
    retriever: Retriever | None,
    mcp: McpClient | None,
    mcp_tools: Sequence[Any],
    evidence: EvidenceLog,
    on_submit: Callable[[DraftAnswer], None],
) -> list[BetaAsyncFunctionTool]:
    return [
        search_tool(retriever, evidence),
        *(mcp_tool(t, mcp, evidence) for t in mcp_tools),
        submit_answer_tool(evidence, on_submit),
    ]


def review_tools(*, claim_count: Callable[[], int], on_submit: Callable[[Review], None]) -> list[BetaAsyncFunctionTool]:
    return [submit_review_tool(claim_count, on_submit)]


def agent_tool_definitions(tools: Sequence[BetaAsyncFunctionTool]) -> list[dict[str, Any]]:
    """The agent's `tools` field: one custom tool per runnable tool, with the same name and schema."""
    return [
        {
            "type": "custom",
            "name": t.name,
            "description": t.description,
            "input_schema": t.input_schema,
            "permission_policy": dict(PERMISSION_POLICY),
        }
        for t in tools
    ]
