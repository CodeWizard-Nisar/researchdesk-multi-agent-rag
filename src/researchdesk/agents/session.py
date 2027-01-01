"""Run one turn of a Managed Agents session: send a message, answer tool calls, wait for the turn to end.

Two things run side by side:
- the SDK's session tool runner, which runs each custom tool call here and sends its result back;
- a follow loop, which reads the event stream, reconnects when it drops, and decides when the
  turn is over (the session goes idle for any reason but `requires_action`).
"""

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any

import anthropic
from anthropic.lib.tools import BetaAsyncFunctionTool

from .provision import AgentRef

log = logging.getLogger(__name__)

# Lookups from one turn can overlap (the agent often asks for an order and a tier at once).
MAX_CONCURRENT_CALLS = 4


@dataclass
class TurnResult:
    # end_turn, refusal, budget_reached, retries_exhausted, terminated or timeout
    stop: str = ""
    messages: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    tool_calls: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.stop == "end_turn"


class SessionDriver:
    def __init__(self, client: anthropic.AsyncAnthropic, *, turn_timeout_s: float, workspace: str = "default") -> None:
        self.client = client
        self.turn_timeout_s = turn_timeout_s
        self.workspace = workspace
        self.reconnect_delay_s = 1.0

    def console_url(self, session_id: str) -> str:
        return f"https://platform.claude.com/workspaces/{self.workspace}/agents/sessions/{session_id}"

    async def create_session(self, agent: AgentRef, *, environment_id: str, title: str, budget_cents: int) -> str:
        params: dict[str, Any] = {
            "agent": agent.param(),
            "environment_id": environment_id,
            "title": title[:200],
            "budget": {"type": "limit", "max_list_cost": {"amount": str(budget_cents), "currency": "USD"}},
        }
        try:
            # Async tools let the agent keep going while a lookup runs.
            session = await self.client.beta.sessions.create(**params, async_tools={"type": "enabled"})
        except anthropic.BadRequestError as e:
            if "async_tools_unsupported" not in str(e.body):
                raise
            log.warning("async tools are not available for this agent; starting the session without them")
            session = await self.client.beta.sessions.create(**params)
        log.info("session %s: %s", session.id, self.console_url(session.id))
        return session.id

    async def cost_cents(self, session_id: str) -> int | None:
        """The session's spend so far at list prices, in cents."""
        try:
            session = await self.client.beta.sessions.retrieve(session_id)
            return int(session.usage.list_cost.amount)
        except (anthropic.APIError, AttributeError, TypeError, ValueError):
            return None

    async def run_turn(self, session_id: str, text: str, tools: list[BetaAsyncFunctionTool]) -> TurnResult:
        result = TurnResult()
        events = self.client.beta.sessions.events
        # Everything already in the session belongs to earlier turns.
        seen = {e.id async for e in events.list(session_id)}

        runner = events.tool_runner(session_id, tools=tools, max_idle=None, max_concurrent_calls=MAX_CONCURRENT_CALLS)

        async def run_tools() -> None:
            async for call in runner:
                result.tool_calls.append(call.name + (" (error)" if call.is_error else ""))

        async with asyncio.TaskGroup() as group:
            tools_task = group.create_task(run_tools())
            try:
                await asyncio.wait_for(self._follow(session_id, text, seen, result), self.turn_timeout_s)
            except TimeoutError:
                result.stop = "timeout"
                result.errors.append(f"the turn took longer than {self.turn_timeout_s:.0f}s and was interrupted")
                await self._send(session_id, [{"type": "user.interrupt"}])
            finally:
                tools_task.cancel()
        return result

    async def _send(self, session_id: str, events: list[dict[str, Any]]) -> None:
        await self.client.with_options(max_retries=10).beta.sessions.events.send(session_id, events=events)

    async def _follow(self, session_id: str, text: str, seen: set[str], result: TurnResult) -> None:
        events = self.client.beta.sessions.events
        await self._send(session_id, [{"type": "user.message", "content": [{"type": "text", "text": text}]}])
        while True:
            try:
                # Open the stream before reading the history, so no event falls between the two.
                async with await events.stream(session_id) as stream:
                    async for event in events.list(session_id):
                        if getattr(event, "processed_at", None) and await self._handle(session_id, event, seen, result):
                            return
                    async for event in stream:
                        if await self._handle(session_id, event, seen, result):
                            return
            except anthropic.APIStatusError as e:
                if e.status_code in (400, 401, 403, 404):
                    raise
                log.warning("event stream failed, reconnecting: %s", e)
            except anthropic.APIConnectionError as e:
                log.warning("event stream dropped, reconnecting: %s", e)
            # The stream also ends without an error after a while with no events; read the history again.
            await asyncio.sleep(self.reconnect_delay_s)

    async def _handle(self, session_id: str, event: Any, seen: set[str], result: TurnResult) -> bool:
        """Record one event. True when the turn is over."""
        event_id = getattr(event, "id", None)
        if not event_id or event_id in seen:
            return False
        seen.add(event_id)

        match event.type:
            case "agent.message":
                text = "".join(b.text for b in event.content if getattr(b, "type", "") == "text").strip()
                if text:
                    result.messages.append(text)
            case "agent.custom_tool_use" | "agent.tool_use" | "agent.mcp_tool_use" if (
                getattr(event, "evaluated_permission", None) == "ask"
            ):
                # No tool here asks for approval, and no one is watching a run to give it.
                await self._send(
                    session_id,
                    [
                        {
                            "type": "user.tool_confirmation",
                            "tool_use_id": event_id,
                            "result": "deny",
                            "deny_message": "No one is available to approve this call. Continue without it.",
                        }
                    ],
                )
            case "session.error":
                error = event.error
                result.errors.append(f"{getattr(error, 'type', 'error')}: {getattr(error, 'message', '')}".strip())
            case "session.status_idle":
                details = getattr(event, "stop_details", None)
                if details is not None and getattr(details, "type", None) == "refusal":
                    result.errors.append("the model declined this request")
                    result.stop = "refusal"
                if event.stop_reason.type == "requires_action":
                    return False  # waiting on a tool result or a confirmation: keep reading
                result.stop = result.stop or event.stop_reason.type
                return True
            case "session.status_terminated":
                result.stop = "terminated"
                return True
        return False
