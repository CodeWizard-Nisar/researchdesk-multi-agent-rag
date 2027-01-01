"""One question, end to end: research, review, at most one revision, review again.

    Research agent --draft--> QA Reviewer --approve--> answer
                      ^            |
                      +--fixes-----+   (once; a second "revise" goes out marked not approved)

The two agents run in separate sessions, so the reviewer judges the draft only against the
sources it cites, without the Research agent's reasoning. The loop is in code, not left to the
model, so "send back once" always holds.
"""

import logging
import re
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any, Literal, Protocol

from anthropic.lib.tools import BetaAsyncFunctionTool, beta_async_tool

from ..retrieval import Retriever
from . import prompts
from .evidence import EvidenceLog, Source
from .provision import AgentRef, Deployment
from .schemas import DraftAnswer, Review, cited_ids
from .session import TurnResult
from .tools import McpClient, research_tools, review_tools

log = logging.getLogger(__name__)

Status = Literal["approved", "approved_after_revision", "not_approved", "failed"]
Role = Literal["research", "reviewer"]
Stage = Literal["research", "review", "revision", "second_review"]


@dataclass(frozen=True)
class Progress:
    """Something that happened during a question: a stage began, a session started, a tool ran."""

    kind: Literal["stage", "session", "tool"]
    stage: Stage | None = None
    role: Role | None = None
    session_id: str | None = None
    tool: str | None = None
    input: dict[str, Any] | None = None
    status: Literal["started", "done", "error"] | None = None
    # For a finished tool call: the source ids it returned, or the error it reported.
    detail: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in asdict(self).items() if v is not None}


OnEvent = Callable[[Progress], None]


class Sessions(Protocol):
    """What the pipeline needs from Managed Agents. `SessionDriver` in production, a fake in tests."""

    async def create_session(self, agent: AgentRef, *, environment_id: str, title: str, budget_cents: int) -> str: ...

    async def run_turn(self, session_id: str, text: str, tools: list[BetaAsyncFunctionTool]) -> TurnResult: ...

    async def cost_cents(self, session_id: str) -> int | None: ...

    def console_url(self, session_id: str) -> str: ...


@dataclass
class AnswerResult:
    question: str
    status: Status
    draft: DraftAnswer | None = None
    sources: list[Source] = field(default_factory=list)
    reviews: list[Review] = field(default_factory=list)
    sessions: dict[str, str] = field(default_factory=dict)  # role -> session id
    cost_cents: int | None = None
    error: str | None = None


class ResearchDesk:
    def __init__(
        self,
        sessions: Sessions,
        deployment: Deployment,
        *,
        retriever: Retriever | None,
        mcp: McpClient | None,
        mcp_tools: list[Any],
        today: date,
        budget_cents: int,
    ) -> None:
        self.sessions = sessions
        self.deployment = deployment
        self.retriever = retriever
        self.mcp = mcp
        self.mcp_tools = mcp_tools
        self.today = today
        self.budget_cents = budget_cents

    async def _session(self, agent: AgentRef, title: str) -> str:
        return await self.sessions.create_session(
            agent, environment_id=self.deployment.environment_id, title=title, budget_cents=self.budget_cents
        )

    async def ask(self, question: str, on_event: OnEvent | None = None) -> AnswerResult:
        """Answer one question. `on_event` hears each stage, session and tool call as it happens."""
        result = AnswerResult(question=question, status="failed")
        try:
            await self._ask(question, result, on_event or (lambda _: None))
        finally:
            costs = [await self.sessions.cost_cents(s) for s in result.sessions.values()]
            result.cost_cents = sum(c for c in costs if c is not None) if any(c is not None for c in costs) else None
        return result

    async def _ask(self, question: str, result: AnswerResult, emit: OnEvent) -> None:
        evidence = EvidenceLog()
        drafts: list[DraftAnswer] = []
        reviews: list[Review] = []
        rtools = research_tools(
            retriever=self.retriever, mcp=self.mcp, mcp_tools=self.mcp_tools, evidence=evidence, on_submit=drafts.append
        )
        vtools = review_tools(claim_count=lambda: len(drafts[-1].claims) if drafts else 0, on_submit=reviews.append)
        rtools = [observed(t, "research", emit) for t in rtools]
        vtools = [observed(t, "reviewer", emit) for t in vtools]

        async def start(role: Role) -> str:
            agent = self.deployment.research if role == "research" else self.deployment.reviewer
            session_id = await self._session(agent, f"{'Research' if role == 'research' else 'Review'}: {question}")
            result.sessions[role] = session_id
            emit(Progress("session", role=role, session_id=session_id))
            return session_id

        def finish(status: Status, error: str | None = None) -> None:
            result.status = status
            result.error = error
            result.draft = drafts[-1] if drafts else None
            result.sources = evidence.select(cited_ids(result.draft)) if result.draft else []
            result.reviews = list(reviews)

        emit(Progress("stage", stage="research"))
        research = await start("research")
        turn = await self.sessions.run_turn(research, prompts.research_message(question, self.today), rtools)
        if not drafts:
            return finish("failed", _turn_error("the Research agent did not submit an answer", turn))

        emit(Progress("stage", stage="review"))
        reviewer = await start("reviewer")
        draft = drafts[-1]
        message = prompts.review_message(question, self.today, draft, evidence.select(cited_ids(draft)))
        turn = await self.sessions.run_turn(reviewer, message, vtools)
        if not reviews:
            return finish("failed", _turn_error("the QA Reviewer did not submit a review", turn))
        if reviews[-1].verdict == "approve":
            return finish("approved")

        # Sent back, once.
        emit(Progress("stage", stage="revision"))
        submitted = len(drafts)
        turn = await self.sessions.run_turn(research, prompts.revision_message(reviews[-1]), rtools)
        if len(drafts) == submitted:
            return finish("not_approved", _turn_error("the Research agent did not submit a revised answer", turn))

        emit(Progress("stage", stage="second_review"))
        draft = drafts[-1]
        reviewed = len(reviews)
        message = prompts.second_review_message(draft, evidence.select(cited_ids(draft)))
        turn = await self.sessions.run_turn(reviewer, message, vtools)
        if len(reviews) == reviewed:
            return finish("not_approved", _turn_error("the QA Reviewer did not review the revised answer", turn))
        finish("approved_after_revision" if reviews[-1].verdict == "approve" else "not_approved")


RETURNED_IDS = re.compile(r"^\[([DR]\d+)\]", re.MULTILINE)


def observed(tool: BetaAsyncFunctionTool, role: Role, emit: OnEvent) -> BetaAsyncFunctionTool:
    """The same tool (name, description, schema), reporting each call's start and outcome."""

    async def call(**kwargs: Any) -> Any:
        emit(Progress("tool", role=role, tool=tool.name, input=kwargs, status="started"))
        try:
            output = await tool.call(kwargs)
        except Exception as e:
            emit(Progress("tool", role=role, tool=tool.name, input=kwargs, status="error", detail=str(e)[:500]))
            raise
        ids = RETURNED_IDS.findall(output) if isinstance(output, str) else []
        detail = ", ".join(dict.fromkeys(ids)) if ids else None
        emit(Progress("tool", role=role, tool=tool.name, input=kwargs, status="done", detail=detail))
        return output

    return beta_async_tool(call, name=tool.name, description=tool.description, input_schema=tool.input_schema)


def _turn_error(what: str, turn: TurnResult) -> str:
    details = [f"the turn ended with {turn.stop or 'no stop reason'}", *turn.errors]
    return f"{what} ({'; '.join(details)})"
