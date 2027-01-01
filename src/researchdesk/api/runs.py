"""Runs: one question each, answered in the background, with a log of progress events to stream.

A run is kept in memory while the server is up and saved to RUNS_DIR/<id>.json when it is
created and when it ends. Runs that were still going when the server stopped are loaded back
as "interrupted".
"""

import asyncio
import logging
import secrets
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

import anthropic

from ..agents.pipeline import AnswerResult, OnEvent, Progress
from ..agents.runtime import UsageError
from .models import FINISHED, RunEvent, RunFile, RunOut, RunStatus, RunSummary, SessionOut, SourceOut

log = logging.getLogger(__name__)

INTERRUPTED = "The server stopped before this question was answered. Ask it again."


class Backend(Protocol):
    """What the API needs from the agents. `Runtime` in production, a fake in tests."""

    async def ask(self, question: str, on_event: OnEvent | None = None) -> AnswerResult: ...

    def console_url(self, session_id: str) -> str: ...

    def agents_ready(self) -> bool: ...

    async def mcp_reachable(self) -> bool: ...


def _now() -> datetime:
    return datetime.now(UTC)


class Run:
    def __init__(self, data: RunOut, events: list[RunEvent] | None = None) -> None:
        self.data = data
        self.events: list[RunEvent] = events or []
        # Replaced on every new event; followers wait on the one they saw.
        self._tick = asyncio.Event()

    @property
    def id(self) -> str:
        return self.data.id

    @property
    def finished(self) -> bool:
        return self.data.status in FINISHED

    def add_event(self, type_: str, **fields: Any) -> RunEvent:
        event = RunEvent(seq=len(self.events) + 1, at=_now(), type=type_, **fields)
        self.events.append(event)
        self._tick.set()
        self._tick = asyncio.Event()
        return event

    def set_status(self, status: RunStatus, error: str | None = None) -> None:
        self.data.status = status
        if status == "running":
            self.data.started_at = _now()
        if status in FINISHED:
            self.data.finished_at = _now()
        if error:
            self.data.error = error
        self.add_event("status", status=status, error=error)

    def add_progress(self, progress: Progress, console_url: Callable[[str], str]) -> None:
        fields = progress.to_dict()
        kind = fields.pop("kind")
        if kind == "session" and progress.session_id:
            fields["url"] = console_url(progress.session_id)
        self.add_event(kind, **fields)

    def finish(self, result: AnswerResult, console_url: Callable[[str], str]) -> None:
        d = self.data
        if result.draft:
            d.answer = result.draft.answer
            d.claims = list(result.draft.claims)
        d.sources = [SourceOut(id=s.id, kind=s.kind, label=s.label, text=s.text) for s in result.sources]
        d.reviews = list(result.reviews)
        d.sessions = [SessionOut(role=role, id=sid, url=console_url(sid)) for role, sid in result.sessions.items()]
        d.cost_cents = result.cost_cents
        self.set_status(result.status, result.error)

    async def follow(self, after: int = 0) -> AsyncIterator[RunEvent]:
        """Every event after sequence number `after`, then new ones as they happen, until the run ends."""
        sent = max(after, 0)
        while True:
            tick = self._tick
            while sent < len(self.events):
                yield self.events[sent]
                sent += 1
            if self.finished:
                return
            await tick.wait()

    def to_file(self) -> RunFile:
        return RunFile(**self.data.model_dump(), events=self.events)

    def summary(self) -> RunSummary:
        return RunSummary(**self.data.model_dump(include=set(RunSummary.model_fields)))


class RunStore:
    def __init__(self, directory: Path | None) -> None:
        self.directory = directory
        self._runs: dict[str, Run] = {}
        if directory is not None:
            directory.mkdir(parents=True, exist_ok=True)
            self._load()

    def _load(self) -> None:
        assert self.directory is not None
        for path in sorted(self.directory.glob("*.json")):
            try:
                saved = RunFile.model_validate_json(path.read_text(encoding="utf-8"))
            except ValueError:
                log.warning("skipping unreadable run file %s", path)
                continue
            run = Run(RunOut(**saved.model_dump(exclude={"events"})), list(saved.events))
            if not run.finished:
                run.set_status("interrupted", INTERRUPTED)
                self.save(run)
            self._runs[run.id] = run

    def create(self, question: str) -> Run:
        now = _now()
        run_id = f"{now:%Y%m%d-%H%M%S}-{secrets.token_hex(3)}"
        run = Run(RunOut(id=run_id, question=question, status="queued", created_at=now))
        run.add_event("status", status="queued")
        self._runs[run_id] = run
        self.save(run)
        return run

    def get(self, run_id: str) -> Run | None:
        return self._runs.get(run_id)

    def recent(self, limit: int) -> list[Run]:
        return sorted(self._runs.values(), key=lambda r: r.data.created_at, reverse=True)[:limit]

    def count(self, status: RunStatus) -> int:
        return sum(1 for r in self._runs.values() if r.data.status == status)

    def save(self, run: Run) -> None:
        if self.directory is None:
            return
        path = self.directory / f"{run.id}.json"
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(run.to_file().model_dump_json(indent=2), encoding="utf-8")
        tmp.replace(path)


class QueueFull(Exception):
    pass


def describe_error(e: Exception) -> str:
    """A message for the person who asked, without a traceback."""
    if isinstance(e, UsageError):
        return str(e)
    if isinstance(e, anthropic.AuthenticationError):
        return "The Claude API refused the credentials. Run `ant auth login`, or set ANTHROPIC_API_KEY."
    if isinstance(e, anthropic.APIStatusError):
        return f"The Claude API returned an error ({e.status_code}): {e.message}"
    if isinstance(e, anthropic.APIConnectionError):
        return "Could not reach the Claude API. Check the network and try again."
    return f"Something went wrong while answering ({type(e).__name__}). The server log has the details."


class Executor:
    """Answers runs in the background, at most `max_concurrent` at a time."""

    def __init__(self, store: RunStore, backend: Backend, *, max_concurrent: int, max_queued: int) -> None:
        self.store = store
        self.backend = backend
        self.max_queued = max_queued
        self._slots = asyncio.Semaphore(max_concurrent)
        self._tasks: set[asyncio.Task[None]] = set()

    def submit(self, question: str) -> Run:
        if self.store.count("queued") >= self.max_queued:
            raise QueueFull
        run = self.store.create(question)
        task = asyncio.create_task(self._run(run), name=f"run {run.id}")
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return run

    async def _run(self, run: Run) -> None:
        try:
            async with self._slots:
                run.set_status("running")
                self.store.save(run)
                result = await self.backend.ask(
                    run.data.question, lambda p: run.add_progress(p, self.backend.console_url)
                )
                run.finish(result, self.backend.console_url)
        except asyncio.CancelledError:
            run.set_status("interrupted", INTERRUPTED)
            raise
        except Exception as e:
            if not isinstance(e, UsageError | anthropic.APIError):
                log.exception("run %s failed", run.id)
            run.set_status("failed", describe_error(e))
        finally:
            self.store.save(run)

    async def idle(self) -> None:
        """Wait until every submitted run has ended (for tests and shutdown)."""
        while self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)

    async def shutdown(self) -> None:
        for task in self._tasks:
            task.cancel()
        await self.idle()
