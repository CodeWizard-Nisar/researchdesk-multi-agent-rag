"""The web API the React app talks to.

    uv run researchdesk-api        # http://127.0.0.1:8200, docs at /docs

    POST /api/runs                 ask a question; answered in the background
    GET  /api/runs/{id}/events     its progress, as server-sent events, ending with the answer
    GET  /api/runs/{id}            the run: status, answer, sources, reviews, cost, Console links
    GET  /api/runs                 recent runs
    GET  /api/health               whether the agents are set up and the MCP server is reachable

A question takes minutes (several agent turns), so asking returns at once with a run id, and
the events stream says what is happening until the answer is ready.
"""

import hmac
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.sse import EventSourceResponse, ServerSentEvent

from ..config import Settings, get_settings
from .models import AskRequest, ErrorBody, Health, RunEvent, RunOut, RunSummary
from .runs import Backend, Executor, QueueFull, Run, RunStore

VERSION = "0.1.0"
ERRORS = {401: {"model": ErrorBody}, 404: {"model": ErrorBody}}
EVENTS_PATH = "/api/runs/{run_id}/events"


def document_events(schema: dict[str, Any]) -> None:
    """FastAPI describes a server-sent event's data as a plain string. Say what it is (a RunEvent,
    then a RunOut in the last, `result`, event), so the React app's types cover the stream, and
    mark the stream's errors as the JSON they are."""
    ref = "#/components/schemas/{model}"
    schema["components"]["schemas"]["RunEvent"] = RunEvent.model_json_schema(ref_template=ref, mode="serialization")
    responses = schema["paths"][EVENTS_PATH]["get"]["responses"]
    responses["200"] = {
        "description": "Server-sent events: each RunEvent in order, then one `result` event with the RunOut.",
        "content": {
            "text/event-stream": {
                "itemSchema": {
                    "type": "object",
                    "required": ["event", "data"],
                    "properties": {
                        "event": {"type": "string", "enum": ["status", "stage", "session", "tool", "result"]},
                        "id": {"type": "string", "description": "The RunEvent's seq. The result event has none."},
                        "data": {
                            "oneOf": [{"$ref": ref.format(model="RunEvent")}, {"$ref": ref.format(model="RunOut")}]
                        },
                    },
                }
            }
        },
    }
    for code in ("401", "404"):
        content = responses[code]["content"]
        responses[code]["content"] = {"application/json": content.pop("text/event-stream")}


def error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message})


def create_app(settings: Settings, backend: Backend, *, store: RunStore | None = None) -> FastAPI:
    store = store if store is not None else RunStore(Path(settings.runs_dir))
    executor = Executor(
        store, backend, max_concurrent=settings.max_concurrent_runs, max_queued=settings.max_queued_runs
    )
    token = settings.api_token.get_secret_value() if settings.api_token else None

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await executor.shutdown()

    app = FastAPI(
        title="ResearchDesk API",
        version=VERSION,
        description="Ask Halvora's Research agent a question; the QA Reviewer checks the answer before it comes back.",
        lifespan=lifespan,
    )
    app.state.executor = executor
    default_openapi = app.openapi

    def openapi() -> dict[str, Any]:
        if app.openapi_schema is None:
            document_events(default_openapi())
        return app.openapi_schema  # type: ignore[return-value]

    app.openapi = openapi  # type: ignore[method-assign]
    app.state.store = store
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list(),
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type", "Last-Event-ID"],
    )

    def require_token(authorization: Annotated[str | None, Header()] = None) -> None:
        if token and not hmac.compare_digest(authorization or "", f"Bearer {token}"):
            raise error(401, "unauthorized", "Send Authorization: Bearer <token>.")

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException) -> JSONResponse:
        body = exc.detail if isinstance(exc.detail, dict) else {"code": "error", "message": str(exc.detail)}
        return JSONResponse(body, status_code=exc.status_code, headers=exc.headers)

    def get_run(run_id: str) -> Run:
        run = store.get(run_id)
        if run is None:
            raise error(404, "run_not_found", f"No run with id {run_id}.")
        return run

    guarded = [Depends(require_token)]

    @app.get("/api/health")
    async def health() -> Health:
        return Health(
            agents_ready=backend.agents_ready(),
            mcp_reachable=await backend.mcp_reachable(),
            vector_store=settings.vector_store,
            research_model=settings.research_model,
            reviewer_model=settings.reviewer_model,
        )

    @app.post(
        "/api/runs",
        status_code=202,
        dependencies=guarded,
        responses={**ERRORS, 409: {"model": ErrorBody}, 429: {"model": ErrorBody}},
    )
    async def ask(body: AskRequest) -> RunOut:
        """Ask a question. It is answered in the background: follow /api/runs/{id}/events."""
        if not backend.agents_ready():
            raise error(409, "agents_not_set_up", "The agents are not set up: run `uv run researchdesk-agents setup`.")
        try:
            run = executor.submit(body.question)
        except QueueFull:
            raise error(
                429, "too_many_questions", "Too many questions are waiting. Try again in a few minutes."
            ) from None
        return run.data

    @app.get("/api/runs", dependencies=guarded, responses=ERRORS)
    async def list_runs(limit: Annotated[int, Query(ge=1, le=200)] = 50) -> list[RunSummary]:
        return [r.summary() for r in store.recent(limit)]

    @app.get("/api/runs/{run_id}", dependencies=guarded, responses=ERRORS)
    async def read_run(run_id: str) -> RunOut:
        return get_run(run_id).data

    @app.get(EVENTS_PATH, response_class=EventSourceResponse, dependencies=guarded, responses=ERRORS)
    async def run_events(
        # A dependency, so an unknown id is a 404 before the stream starts.
        run: Annotated[Run, Depends(get_run)],
        last_event_id: Annotated[int | None, Header(ge=0)] = None,
        after: Annotated[int | None, Query(ge=0, description="Resume after this seq (or send Last-Event-ID).")] = None,
    ) -> AsyncIterator[ServerSentEvent]:
        """Every progress event (replayed from the start, or after Last-Event-ID), then a final
        `result` event with the whole run. The stream ends there."""
        async for event in run.follow(after=last_event_id if last_event_id is not None else (after or 0)):
            yield ServerSentEvent(id=str(event.seq), event=event.type, data=event)
        yield ServerSentEvent(event="result", data=run.data)

    return app


def app_from_settings(settings: Settings | None = None) -> FastAPI:
    from ..agents.runtime import Runtime

    settings = settings or get_settings()
    return create_app(settings, Runtime(settings))


def main() -> None:
    settings = get_settings()
    uvicorn.run(app_from_settings(settings), host=settings.api_host, port=settings.api_port)


if __name__ == "__main__":
    main()
