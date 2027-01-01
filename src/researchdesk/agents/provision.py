"""Create the Managed Agents environment and the two agents once, and keep them in step with the code.

    uv run researchdesk-agents setup

The first run creates them and saves their ids to AGENTS_FILE (.agents.json). Later runs update
the same agents in place: an update that changes something makes a new agent version, one that
changes nothing keeps the current version. Sessions then start from the saved ids.
"""

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from ..config import Settings
from .prompts import RESEARCH_SYSTEM, REVIEWER_SYSTEM

ENVIRONMENT_NAME = "researchdesk"
# The agents only call custom tools, which run in this app, so their sandbox needs no network at all.
ENVIRONMENT_CONFIG = {"type": "cloud", "networking": {"type": "limited"}}


@dataclass(frozen=True)
class AgentRef:
    id: str
    version: int

    def param(self) -> dict[str, Any]:
        return {"type": "agent", "id": self.id, "version": self.version}


@dataclass(frozen=True)
class Deployment:
    environment_id: str
    research: AgentRef
    reviewer: AgentRef

    @classmethod
    def load(cls, path: Path) -> "Deployment | None":
        """The saved deployment, or None if setup has not completed."""
        data = _read_state(path)
        if not all(data.get(k) for k in ("environment_id", "research", "reviewer")):
            return None
        return cls(
            environment_id=data["environment_id"],
            research=AgentRef(**data["research"]),
            reviewer=AgentRef(**data["reviewer"]),
        )


def _read_state(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _write_state(path: Path, state: dict[str, Any]) -> None:
    path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")


def research_spec(settings: Settings, tools: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "name": "ResearchDesk Research agent",
        "description": "Answers Halvora staff questions from company documents and live records, with citations.",
        "model": {"id": settings.research_model, "effort": settings.research_effort},
        "system": RESEARCH_SYSTEM,
        "tools": tools,
    }


def reviewer_spec(settings: Settings, tools: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "name": "ResearchDesk QA Reviewer",
        "description": "Checks each claim of a drafted answer against its cited sources; approves or sends it back.",
        "model": {"id": settings.reviewer_model, "effort": settings.reviewer_effort},
        "system": REVIEWER_SYSTEM,
        "tools": tools,
    }


async def _sync_agent(client: Any, saved: AgentRef | None, spec: dict[str, Any]) -> tuple[AgentRef, str]:
    """Create the agent, or update the saved one in place. Returns its id and version, and what happened."""
    if saved is None:
        agent = await client.beta.agents.create(**spec)
        return AgentRef(agent.id, agent.version), "created"
    current = await client.beta.agents.retrieve(saved.id)
    # Passing the version we just read makes a concurrent edit fail with a 409 instead of being overwritten.
    agent = await client.beta.agents.update(saved.id, version=current.version, **spec)
    return AgentRef(agent.id, agent.version), "updated" if agent.version != current.version else "unchanged"


async def provision(
    client: Any,
    settings: Settings,
    *,
    research_tools: list[dict[str, Any]],
    reviewer_tools: list[dict[str, Any]],
    path: Path,
) -> tuple[Deployment, dict[str, str]]:
    # State is saved after every step, so a failed run (a bad key, a model the account can't use) can be
    # re-run without creating a second environment or agent.
    state = _read_state(path)
    report: dict[str, str] = {}

    if state.get("environment_id"):
        report["environment"] = "kept"
    else:
        environment = await client.beta.environments.create(name=ENVIRONMENT_NAME, config=ENVIRONMENT_CONFIG)
        state["environment_id"] = environment.id
        report["environment"] = "created"
        _write_state(path, state)

    for key, spec in (
        ("research", research_spec(settings, research_tools)),
        ("reviewer", reviewer_spec(settings, reviewer_tools)),
    ):
        saved = AgentRef(**state[key]) if state.get(key) else None
        ref, report[key] = await _sync_agent(client, saved, spec)
        state[key] = asdict(ref)
        _write_state(path, state)

    deployment = Deployment.load(path)
    assert deployment is not None
    return deployment, report
