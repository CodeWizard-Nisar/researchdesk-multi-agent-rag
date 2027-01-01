"""Everything one question needs, wired from the settings. Shared by the command line and the web API."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path

import anthropic
from mcp import Client

from ..config import Settings
from ..retrieval import Retriever
from ..store import store_from_settings
from .pipeline import AnswerResult, OnEvent, ResearchDesk
from .provision import Deployment
from .session import SessionDriver


class UsageError(Exception):
    """A problem the person running ResearchDesk can fix: shown as is, without a traceback."""


@asynccontextmanager
async def connect_mcp(url: str) -> AsyncIterator[Client]:
    async with AsyncExitStack() as stack:
        try:
            client = await stack.enter_async_context(Client(url))
        except Exception as e:
            raise UsageError(
                f"Could not reach the MCP server at {url}. Start the internal API and the MCP server "
                f"(see services/internal-api), or set MCP_URL. ({type(e).__name__})"
            ) from e
        yield client


def make_client(settings: Settings) -> anthropic.AsyncAnthropic:
    if settings.anthropic_api_key:
        return anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key.get_secret_value())
    return anthropic.AsyncAnthropic()


def make_retriever(settings: Settings) -> Retriever:
    return Retriever(
        store_from_settings(settings),
        top_k=settings.search_top_k,
        top_n=settings.rerank_top_n,
        rerank_enabled=settings.rerank_enabled,
    )


class Runtime:
    """The retriever and the Claude client are made once; each question connects to the MCP server anew,
    so a restarted MCP server is picked up without restarting this process."""

    def __init__(
        self,
        settings: Settings,
        *,
        client: anthropic.AsyncAnthropic | None = None,
        retriever: Retriever | None = None,
    ) -> None:
        self.settings = settings
        self.driver = SessionDriver(
            client or make_client(settings),
            turn_timeout_s=settings.turn_timeout_s,
            workspace=settings.anthropic_workspace,
        )
        self.retriever = retriever or make_retriever(settings)

    def deployment(self) -> Deployment | None:
        """Read each time, so re-running `setup` takes effect without a restart."""
        return Deployment.load(Path(self.settings.agents_file))

    def agents_ready(self) -> bool:
        return self.deployment() is not None

    def console_url(self, session_id: str) -> str:
        return self.driver.console_url(session_id)

    async def mcp_reachable(self, timeout_s: float = 3.0) -> bool:
        try:
            async with asyncio.timeout(timeout_s), connect_mcp(self.settings.mcp_url) as mcp:
                await mcp.list_tools()
            return True
        except Exception:  # any failure to connect or list means "not reachable"
            return False

    async def ask(self, question: str, on_event: OnEvent | None = None) -> AnswerResult:
        deployment = self.deployment()
        if deployment is None:
            raise UsageError(
                f"The agents are not set up: run `uv run researchdesk-agents setup` ({self.settings.agents_file} is missing)."
            )
        async with connect_mcp(self.settings.mcp_url) as mcp:
            mcp_tools = (await mcp.list_tools()).tools
            desk = ResearchDesk(
                self.driver,
                deployment,
                retriever=self.retriever,
                mcp=mcp,
                mcp_tools=mcp_tools,
                today=self.settings.today(),
                budget_cents=self.settings.session_budget_cents,
            )
            return await desk.ask(question, on_event)
