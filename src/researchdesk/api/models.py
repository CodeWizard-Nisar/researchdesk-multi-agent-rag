"""The web API's request and response bodies. The React app's types are generated from these (OpenAPI)."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..agents.schemas import Claim, Review

RunStatus = Literal["queued", "running", "approved", "approved_after_revision", "not_approved", "failed", "interrupted"]
FINISHED: frozenset[str] = frozenset({"approved", "approved_after_revision", "not_approved", "failed", "interrupted"})


class Out(BaseModel):
    """A response body. Every field is always sent, defaults included, so the schema marks them
    all required and the app's types need no checks for missing fields."""

    model_config = ConfigDict(json_schema_serialization_defaults_required=True)


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=2000, description="The question, in plain language.")

    @field_validator("question", mode="before")
    @classmethod
    def _strip(cls, v: Any) -> Any:
        return v.strip() if isinstance(v, str) else v


class SourceOut(Out):
    id: str = Field(description="The id the answer cites, e.g. D1 or R2.")
    kind: Literal["document", "record"]
    label: str
    text: str


class SessionOut(Out):
    role: Literal["research", "reviewer"]
    id: str
    url: str = Field(description="The session in the Claude Console, with every tool call.")


class RunEvent(Out):
    """One step of a run, as the events stream sends it."""

    seq: int = Field(description="1, 2, 3, ... Send the last one you saw as Last-Event-ID to resume.")
    at: datetime
    type: Literal["status", "stage", "session", "tool"]
    # status: the run's new status. tool: started, done or error.
    status: str | None = None
    stage: Literal["research", "review", "revision", "second_review"] | None = None
    role: Literal["research", "reviewer"] | None = None
    session_id: str | None = None
    url: str | None = None
    tool: str | None = None
    input: dict[str, Any] | None = None
    # A finished tool call: the source ids it returned, or its error.
    detail: str | None = None
    error: str | None = None


class RunSummary(Out):
    id: str
    question: str
    status: RunStatus
    created_at: datetime
    finished_at: datetime | None = None
    cost_cents: int | None = None


class RunOut(RunSummary):
    started_at: datetime | None = None
    answer: str | None = Field(default=None, description="With source ids in square brackets, e.g. [D1].")
    claims: list[Claim] = Field(default_factory=list)
    sources: list[SourceOut] = Field(default_factory=list, description="Every source the answer cites.")
    reviews: list[Review] = Field(default_factory=list, description="One or two, in order.")
    sessions: list[SessionOut] = Field(default_factory=list)
    error: str | None = None


class RunFile(RunOut):
    """What is saved to runs/<id>.json."""

    events: list[RunEvent] = Field(default_factory=list)


class Health(Out):
    status: Literal["ok"] = "ok"
    agents_ready: bool = Field(description="`researchdesk-agents setup` has been run.")
    mcp_reachable: bool
    vector_store: str
    research_model: str
    reviewer_model: str


class ErrorBody(Out):
    code: str
    message: str
