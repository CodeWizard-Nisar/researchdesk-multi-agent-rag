"""The web API against a fake backend: asking, the events stream, failures, auth, the queue, saved runs."""

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from researchdesk.agents.evidence import Source
from researchdesk.agents.pipeline import AnswerResult, Progress
from researchdesk.agents.runtime import UsageError
from researchdesk.agents.schemas import Claim, ClaimCheck, DraftAnswer, Review
from researchdesk.api.app import create_app
from researchdesk.api.runs import RunStore
from researchdesk.config import Settings

RESULT = AnswerResult(
    question="Was order 1042 delivered?",
    status="approved",
    draft=DraftAnswer(answer="Yes, on 11 December [R1].", claims=[Claim(text="Delivered 11 Dec.", source_ids=["R1"])]),
    sources=[Source(id="R1", kind="record", label='get_order_status {"order_id": 1042}', text="{...}", ref="x")],
    reviews=[Review(verdict="approve", checks=[ClaimCheck(claim=1, verdict="supported")], summary="Checks out.")],
    sessions={"research": "sesn_r", "reviewer": "sesn_v"},
    cost_cents=42,
)


class FakeBackend:
    def __init__(self, *, result=RESULT, error: Exception | None = None, ready=True, gate: asyncio.Event | None = None):
        self.result, self.error, self.ready, self.gate = result, error, ready, gate
        self.questions: list[str] = []

    async def ask(self, question, on_event=None):
        self.questions.append(question)
        on_event(Progress("stage", stage="research"))
        on_event(Progress("session", role="research", session_id="sesn_r"))
        on_event(Progress("tool", role="research", tool="get_order_status", input={"order_id": 1042}, status="started"))
        if self.gate:
            await self.gate.wait()
        on_event(
            Progress(
                "tool", role="research", tool="get_order_status", input={"order_id": 1042}, status="done", detail="R1"
            )
        )
        if self.error:
            raise self.error
        return self.result

    def console_url(self, session_id):
        return f"https://console.example/{session_id}"

    def agents_ready(self):
        return self.ready

    async def mcp_reachable(self):
        return True


def make(tmp_path: Path, backend: FakeBackend, **settings):
    app = create_app(Settings(_env_file=None, **settings), backend, store=RunStore(tmp_path))
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    return app, client


def parse_sse(text: str) -> list[dict]:
    events = []
    for block in text.replace("\r\n", "\n").split("\n\n"):
        fields = {}
        for line in block.splitlines():
            if line.startswith(":") or ":" not in line:
                continue
            key, _, value = line.partition(":")
            fields[key] = value.removeprefix(" ")
        if "data" in fields:
            events.append({"id": fields.get("id"), "event": fields.get("event"), "data": json.loads(fields["data"])})
    return events


async def ask(client, question="Was order 1042 delivered?", **kwargs):
    return await client.post("/api/runs", json={"question": question}, **kwargs)


async def test_health(tmp_path):
    _, client = make(tmp_path, FakeBackend(ready=False))
    body = (await client.get("/api/health")).json()
    assert body == {
        "status": "ok",
        "agents_ready": False,
        "mcp_reachable": True,
        "vector_store": "local",
        "research_model": "claude-opus-5-6",
        "reviewer_model": "claude-sonnet-5-6",
    }


async def test_ask_answers_in_the_background(tmp_path):
    app, client = make(tmp_path, FakeBackend())
    response = await ask(client, "  Was order 1042 delivered?  ")
    assert response.status_code == 202
    run = response.json()
    assert run["status"] == "queued" and run["question"] == "Was order 1042 delivered?"

    await app.state.executor.idle()
    done = (await client.get(f"/api/runs/{run['id']}")).json()
    assert done["status"] == "approved"
    assert done["answer"] == "Yes, on 11 December [R1]."
    assert done["claims"] == [{"text": "Delivered 11 Dec.", "source_ids": ["R1"]}]
    assert done["sources"][0]["id"] == "R1"
    assert done["reviews"][0]["verdict"] == "approve"
    assert done["sessions"] == [
        {"role": "research", "id": "sesn_r", "url": "https://console.example/sesn_r"},
        {"role": "reviewer", "id": "sesn_v", "url": "https://console.example/sesn_v"},
    ]
    assert done["cost_cents"] == 42 and done["started_at"] and done["finished_at"]

    listed = (await client.get("/api/runs")).json()
    assert [(r["id"], r["status"]) for r in listed] == [(run["id"], "approved")]


async def test_events_replay_then_end_with_the_result(tmp_path):
    app, client = make(tmp_path, FakeBackend())
    run_id = (await ask(client)).json()["id"]
    await app.state.executor.idle()

    events = parse_sse((await client.get(f"/api/runs/{run_id}/events")).text)
    steps = [(e["event"], e["data"].get("status") or e["data"].get("stage") or e["data"].get("role")) for e in events]
    assert steps == [
        ("status", "queued"),
        ("status", "running"),
        ("stage", "research"),
        ("session", "research"),
        ("tool", "started"),
        ("tool", "done"),
        ("status", "approved"),
        ("result", "approved"),
    ]
    assert [e["id"] for e in events[:-1]] == [str(n) for n in range(1, 8)]
    assert events[3]["data"]["url"] == "https://console.example/sesn_r"
    assert events[5]["data"]["detail"] == "R1" and events[5]["data"]["tool"] == "get_order_status"
    assert events[-1]["data"]["answer"] == "Yes, on 11 December [R1]."


async def test_events_resume_after_last_event_id(tmp_path):
    app, client = make(tmp_path, FakeBackend())
    run_id = (await ask(client)).json()["id"]
    await app.state.executor.idle()
    events = parse_sse((await client.get(f"/api/runs/{run_id}/events", headers={"Last-Event-ID": "5"})).text)
    assert [e["id"] for e in events] == ["6", "7", None]
    events = parse_sse((await client.get(f"/api/runs/{run_id}/events?after=6")).text)
    assert [e["event"] for e in events] == ["status", "result"]


async def test_events_follow_a_run_while_it_happens(tmp_path):
    gate = asyncio.Event()
    app, client = make(tmp_path, FakeBackend(gate=gate))
    run_id = (await ask(client)).json()["id"]
    stream = asyncio.create_task(client.get(f"/api/runs/{run_id}/events"))
    await asyncio.sleep(0.05)
    assert not stream.done()  # still waiting on the run
    assert (await client.get(f"/api/runs/{run_id}")).json()["status"] == "running"
    gate.set()
    events = parse_sse((await stream).text)
    assert events[-1]["event"] == "result" and events[-1]["data"]["status"] == "approved"
    await app.state.executor.idle()


async def test_a_usage_error_fails_the_run_with_its_message(tmp_path):
    app, client = make(tmp_path, FakeBackend(error=UsageError("Could not reach the MCP server.")))
    run_id = (await ask(client)).json()["id"]
    await app.state.executor.idle()
    run = (await client.get(f"/api/runs/{run_id}")).json()
    assert run["status"] == "failed" and run["error"] == "Could not reach the MCP server."


async def test_an_unexpected_error_is_reported_without_details(tmp_path):
    app, client = make(tmp_path, FakeBackend(error=RuntimeError("secret internals")))
    run_id = (await ask(client)).json()["id"]
    await app.state.executor.idle()
    run = (await client.get(f"/api/runs/{run_id}")).json()
    assert run["status"] == "failed"
    assert "RuntimeError" in run["error"] and "secret internals" not in run["error"]


async def test_bad_requests(tmp_path):
    _, client = make(tmp_path, FakeBackend())
    assert (await ask(client, "  ")).status_code == 422
    missing = await client.get("/api/runs/nope")
    assert missing.status_code == 404 and missing.json()["code"] == "run_not_found"
    assert (await client.get("/api/runs/nope/events")).status_code == 404

    _, not_ready = make(tmp_path / "other", FakeBackend(ready=False))
    response = await ask(not_ready)
    assert response.status_code == 409 and response.json()["code"] == "agents_not_set_up"


async def test_token_is_required_when_set(tmp_path):
    app, client = make(tmp_path, FakeBackend(), api_token="s3cret")
    assert (await ask(client)).status_code == 401
    assert (await client.get("/api/runs")).status_code == 401
    assert (await client.get("/api/health")).status_code == 200
    assert (await ask(client, headers={"Authorization": "Bearer s3cret"})).status_code == 202
    await app.state.executor.idle()


async def test_questions_wait_their_turn_and_the_queue_has_a_limit(tmp_path):
    gate = asyncio.Event()
    backend = FakeBackend(gate=gate)
    app, client = make(tmp_path, backend, max_concurrent_runs=1, max_queued_runs=1)
    first = (await ask(client, "first question")).json()["id"]
    await asyncio.sleep(0.01)
    second = (await ask(client, "second question")).json()["id"]
    await asyncio.sleep(0.01)
    assert (await client.get(f"/api/runs/{first}")).json()["status"] == "running"
    assert (await client.get(f"/api/runs/{second}")).json()["status"] == "queued"
    third = await ask(client, "third question")
    assert third.status_code == 429 and third.json()["code"] == "too_many_questions"
    gate.set()
    await app.state.executor.idle()
    assert backend.questions == ["first question", "second question"]


async def test_runs_are_saved_and_loaded_back(tmp_path):
    app, client = make(tmp_path, FakeBackend())
    run_id = (await ask(client)).json()["id"]
    await app.state.executor.idle()
    assert (tmp_path / f"{run_id}.json").exists()

    reloaded = RunStore(tmp_path).get(run_id)
    assert reloaded.data.status == "approved" and reloaded.data.answer == "Yes, on 11 December [R1]."
    assert [e.seq for e in reloaded.events] == list(range(1, 8))


async def test_a_run_cut_off_by_a_shutdown_is_interrupted(tmp_path):
    app, client = make(tmp_path, FakeBackend(gate=asyncio.Event()))
    run_id = (await ask(client)).json()["id"]
    await asyncio.sleep(0.01)
    await app.state.executor.shutdown()
    saved = RunStore(tmp_path).get(run_id)
    assert saved.data.status == "interrupted" and "Ask it again" in saved.data.error


def test_a_run_that_was_going_when_the_server_died_loads_as_interrupted(tmp_path):
    store = RunStore(tmp_path)
    run = store.create("what happened?")  # saved as queued, never finished
    reloaded = RunStore(tmp_path).get(run.id)
    assert reloaded.data.status == "interrupted"
    assert reloaded.events[-1].status == "interrupted"
    assert json.loads((tmp_path / f"{run.id}.json").read_text())["status"] == "interrupted"


@pytest.mark.parametrize("origin, allowed", [("http://localhost:5173", True), ("http://evil.example", False)])
async def test_cors_allows_the_configured_origin_only(tmp_path, origin, allowed):
    _, client = make(tmp_path, FakeBackend())
    response = await client.options("/api/runs", headers={"Origin": origin, "Access-Control-Request-Method": "POST"})
    assert (response.headers.get("access-control-allow-origin") == origin) is allowed


def test_openapi_file_is_up_to_date():
    """web/openapi.json is what the React app's types come from: regenerate it after changing the API."""
    from researchdesk.api.openapi import openapi_json

    path = Path(__file__).parents[1] / "web" / "openapi.json"
    assert path.read_text(encoding="utf-8") == openapi_json(), (
        "run `uv run researchdesk-openapi`, then `npm run types` in web/"
    )


def test_openapi_describes_the_events_stream():
    from researchdesk.api.openapi import openapi_json

    schema = json.loads(openapi_json())
    responses = schema["paths"]["/api/runs/{run_id}/events"]["get"]["responses"]
    data = responses["200"]["content"]["text/event-stream"]["itemSchema"]["properties"]["data"]
    assert data["oneOf"] == [{"$ref": "#/components/schemas/RunEvent"}, {"$ref": "#/components/schemas/RunOut"}]
    assert "application/json" in responses["404"]["content"]
    run_out = schema["components"]["schemas"]["RunOut"]
    assert set(run_out["required"]) == set(run_out["properties"])  # every field is always sent
