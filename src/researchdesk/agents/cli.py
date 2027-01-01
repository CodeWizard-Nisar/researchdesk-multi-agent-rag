"""Command line for the agents.

    uv run researchdesk-agents setup                 # create or update the environment and both agents
    uv run researchdesk-agents ask "Can the customer on order 1042 still return their vacuum?"

Both need the internal API and its MCP server running (see services/internal-api), and Claude API
credentials: `ant auth login`, or ANTHROPIC_API_KEY in the environment or in .env.
"""

import argparse
import asyncio
import logging
import sys
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path

import anthropic
from mcp import Client

from ..config import Settings, get_settings
from ..retrieval import Retriever
from ..store import store_from_settings
from .evidence import EvidenceLog
from .pipeline import AnswerResult, ResearchDesk
from .provision import Deployment, provision
from .session import SessionDriver
from .tools import agent_tool_definitions, research_tools, review_tools

STATUS_TEXT = {
    "approved": "approved by the QA Reviewer",
    "approved_after_revision": "approved by the QA Reviewer after one revision",
    "not_approved": "NOT APPROVED: the QA Reviewer still found problems after one revision",
    "failed": "no answer",
}


class UsageError(Exception):
    """A problem the person running the command can fix; printed without a traceback."""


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


async def setup(settings: Settings) -> None:
    async with connect_mcp(settings.mcp_url) as mcp:
        mcp_tools = (await mcp.list_tools()).tools
    research = research_tools(
        retriever=None, mcp=None, mcp_tools=mcp_tools, evidence=EvidenceLog(), on_submit=lambda _: None
    )
    reviewer = review_tools(claim_count=lambda: 0, on_submit=lambda _: None)
    client = make_client(settings)
    deployment, report = await provision(
        client,
        settings,
        research_tools=agent_tool_definitions(research),
        reviewer_tools=agent_tool_definitions(reviewer),
        path=Path(settings.agents_file),
    )
    print(f"environment {deployment.environment_id} ({report['environment']})")
    print(f"Research agent {deployment.research.id} v{deployment.research.version} ({report['research']})")
    print(f"QA Reviewer    {deployment.reviewer.id} v{deployment.reviewer.version} ({report['reviewer']})")
    print(f"saved to {settings.agents_file}")


def print_result(result: AnswerResult, driver: SessionDriver) -> None:
    print(f"\n=== {STATUS_TEXT[result.status]} ===\n")
    if result.draft:
        print(result.draft.answer.strip())
    if result.error:
        print(f"\nError: {result.error}")
    if result.sources:
        print("\nSources:")
        for s in result.sources:
            print(f"  [{s.id}] {s.label}")
    for n, review in enumerate(result.reviews, 1):
        print(f"\nReview {n}: {review.verdict}. {review.summary}")
        for check in review.checks:
            if check.verdict != "supported":
                print(f"  claim {check.claim} {check.verdict}: {check.note}")
        for fix in review.fixes:
            print(f"  fix: {fix}")
    if result.cost_cents is not None:
        print(f"\nCost at list prices: ${result.cost_cents / 100:.2f}")
    for role, session_id in result.sessions.items():
        print(f"{role} session: {driver.console_url(session_id)}")


async def ask(settings: Settings, question: str) -> int:
    deployment = Deployment.load(Path(settings.agents_file))
    if deployment is None:
        print(f"No agents yet: run `uv run researchdesk-agents setup` first ({settings.agents_file} is missing).")
        return 2
    retriever = Retriever(
        store_from_settings(settings),
        top_k=settings.search_top_k,
        top_n=settings.rerank_top_n,
        rerank_enabled=settings.rerank_enabled,
    )
    driver = SessionDriver(
        make_client(settings), turn_timeout_s=settings.turn_timeout_s, workspace=settings.anthropic_workspace
    )
    async with connect_mcp(settings.mcp_url) as mcp:
        mcp_tools = (await mcp.list_tools()).tools
        desk = ResearchDesk(
            driver,
            deployment,
            retriever=retriever,
            mcp=mcp,
            mcp_tools=mcp_tools,
            today=settings.today(),
            budget_cents=settings.session_budget_cents,
        )
        result = await desk.ask(question)
    print_result(result, driver)
    return 0 if result.status in ("approved", "approved_after_revision") else 1


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="ResearchDesk agents on Claude Managed Agents.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("setup", help="create or update the environment and the two agents")
    ask_parser = commands.add_parser("ask", help="answer one question")
    ask_parser.add_argument("question")
    parser.add_argument("-v", "--verbose", action="store_true", help="log each session and tool call")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING, format="%(levelname)s %(message)s")

    settings = get_settings()
    try:
        if args.command == "setup":
            asyncio.run(setup(settings))
            code = 0
        else:
            code = asyncio.run(ask(settings, args.question))
    except anthropic.AuthenticationError:
        print("Claude API credentials were refused. Run `ant auth login`, or set ANTHROPIC_API_KEY.", file=sys.stderr)
        code = 2
    except UsageError as e:
        print(e, file=sys.stderr)
        code = 2
    sys.exit(code)


if __name__ == "__main__":
    main()
