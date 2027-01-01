"""SessionDriver against a fake Managed Agents API: when a turn ends, reconnects, denials, timeouts."""

import asyncio
from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from researchdesk.agents.provision import AgentRef
from researchdesk.agents.session import SessionDriver

REQUEST = httpx2.Request("GET", "https://api.anthropic.com/v1/sessions/sesn_1/events/stream")


def ev(event_id, type_, **fields):
    return SimpleNamespace(id=event_id, type=type_, processed_at="2027-01-01T00:00:00Z", **fields)


def idle(event_id, reason="end_turn", details=None):
    return ev(event_id, "session.status_idle", stop_reason=SimpleNamespace(type=reason), stop_details=details)


def message(event_id, text):
    return ev(event_id, "agent.message", content=[SimpleNamespace(type="text", text=text)])


class FakeStream:
    def __init__(self, events, then):
        self.events, self.then = events, then

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def __aiter__(self):
        return self._iterate()

    async def _iterate(self):
        for event in self.events:
            yield event
        if self.then == "hang":
            await asyncio.sleep(60)
        elif isinstance(self.then, Exception):
            raise self.then


class FakeEvents:
    """`connections` is one (events, then) pair per stream connection; `then` is "end", "hang" or an exception.

    `histories[n]` is what the event list shows after n stream connections (the last one repeats).
    """

    def __init__(self, histories, connections):
        self.histories = [list(h) for h in histories] or [[]]
        self.connections = list(connections)
        self.opened = 0
        self.sent: list[dict] = []
        self.runner_kwargs: dict = {}

    def list(self, session_id, **kwargs):
        events = self.histories[min(self.opened, len(self.histories) - 1)]

        async def iterate():
            for e in events:
                yield e

        return iterate()

    async def stream(self, session_id, **kwargs):
        events, then = self.connections[self.opened]
        self.opened += 1
        return FakeStream(events, then)

    async def send(self, session_id, *, events):
        self.sent.extend(events)

    def tool_runner(self, session_id, **kwargs):
        self.runner_kwargs = kwargs

        async def run():
            await asyncio.Event().wait()  # runs until the driver cancels it
            yield

        return run()


class FakeClient:
    def __init__(self, events: FakeEvents, create=None):
        self.created: list[dict] = []

        async def create_session(**kwargs):
            self.created.append(kwargs)
            if create:
                create(kwargs)
            return SimpleNamespace(id="sesn_1")

        self.beta = SimpleNamespace(sessions=SimpleNamespace(events=events, create=create_session))

    def with_options(self, **kwargs):
        return self


def driver(events, timeout=5.0, create=None) -> tuple[SessionDriver, FakeClient]:
    client = FakeClient(events, create)
    d = SessionDriver(client, turn_timeout_s=timeout)
    d.reconnect_delay_s = 0
    return d, client


async def test_turn_ends_at_end_turn_not_at_requires_action():
    events = FakeEvents(
        histories=[[idle("old_idle")]],  # an earlier turn's idle must not end this one
        connections=[
            (
                [
                    idle("old_idle"),
                    ev("s1", "session.status_running"),
                    idle("s2", reason="requires_action"),
                    message("s3", "Submitted."),
                    idle("s4"),
                ],
                "end",
            )
        ],
    )
    d, _ = driver(events)
    result = await d.run_turn("sesn_1", "hello", tools=[])

    assert result.ok and result.stop == "end_turn"
    assert result.messages == ["Submitted."]
    assert events.sent[0] == {"type": "user.message", "content": [{"type": "text", "text": "hello"}]}
    assert events.runner_kwargs["max_idle"] is None


async def test_reconnects_after_a_drop_and_reads_what_it_missed():
    drop = anthropic.APIConnectionError(request=REQUEST)
    events = FakeEvents(
        # The idle happened while the stream was down: only the history read on reconnecting shows it.
        histories=[[], [], [message("s1", "first"), idle("s2")]],
        connections=[([message("s1", "first")], drop), ([], "hang")],
    )
    d, _ = driver(events)
    result = await d.run_turn("sesn_1", "hello", tools=[])
    assert result.stop == "end_turn"
    assert events.opened == 2
    assert result.messages == ["first"]  # seen on the stream and in the history, counted once


async def test_a_call_that_asks_for_approval_is_denied():
    ask = ev("s1", "agent.custom_tool_use", name="search_documents", input={}, evaluated_permission="ask")
    events = FakeEvents(histories=[[]], connections=[([ask, idle("s2")], "end")])
    d, _ = driver(events)
    await d.run_turn("sesn_1", "hello", tools=[])
    confirmation = events.sent[1]
    assert confirmation["type"] == "user.tool_confirmation"
    assert confirmation["tool_use_id"] == "s1" and confirmation["result"] == "deny"


async def test_errors_and_refusals_are_reported():
    error = ev("s1", "session.error", error=SimpleNamespace(type="model_overloaded_error", message="try later"))
    events = FakeEvents(
        histories=[[]], connections=[([error, idle("s2", details=SimpleNamespace(type="refusal"))], "end")]
    )
    d, _ = driver(events)
    result = await d.run_turn("sesn_1", "hello", tools=[])
    assert result.stop == "refusal" and not result.ok
    assert result.errors == ["model_overloaded_error: try later", "the model declined this request"]


async def test_a_turn_that_runs_too_long_is_interrupted():
    events = FakeEvents(histories=[[]], connections=[([ev("s1", "session.status_running")], "hang")])
    d, _ = driver(events, timeout=0.05)
    result = await d.run_turn("sesn_1", "hello", tools=[])
    assert result.stop == "timeout"
    assert events.sent[-1] == {"type": "user.interrupt"}


async def test_session_has_a_budget_and_async_tools():
    d, client = driver(FakeEvents([[]], []))
    session_id = await d.create_session(AgentRef("agent_r", 3), environment_id="env_1", title="q", budget_cents=150)
    assert session_id == "sesn_1"
    (params,) = client.created
    assert params["agent"] == {"type": "agent", "id": "agent_r", "version": 3}
    assert params["budget"] == {"type": "limit", "max_list_cost": {"amount": "150", "currency": "USD"}}
    assert params["async_tools"] == {"type": "enabled"}


async def test_session_starts_without_async_tools_where_they_are_unsupported():
    def reject_async_tools(params):
        if "async_tools" in params:
            response = httpx2.Response(400, request=REQUEST)
            body = {"error": {"details": {"error_code": "async_tools_unsupported"}}}
            raise anthropic.BadRequestError("unsupported", response=response, body=body)

    d, client = driver(FakeEvents([[]], []), create=reject_async_tools)
    await d.create_session(AgentRef("agent_r", 3), environment_id="env_1", title="q", budget_cents=150)
    assert [("async_tools" in p) for p in client.created] == [True, False]


async def test_other_bad_requests_are_not_swallowed():
    def reject(params):
        raise anthropic.BadRequestError("bad", response=httpx2.Response(400, request=REQUEST), body={"error": {}})

    d, _ = driver(FakeEvents([[]], []), create=reject)
    with pytest.raises(anthropic.BadRequestError):
        await d.create_session(AgentRef("agent_r", 3), environment_id="env_1", title="q", budget_cents=150)
