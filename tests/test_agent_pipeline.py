"""The research -> review -> one revision loop, and provisioning, with scripted agents. No network."""

import json
from datetime import date
from types import SimpleNamespace

import pytest
from anthropic.lib.tools import ToolError

from researchdesk.agents.pipeline import ResearchDesk
from researchdesk.agents.provision import AgentRef, Deployment, provision
from researchdesk.agents.session import TurnResult
from researchdesk.config import Settings

DEPLOYMENT = Deployment(environment_id="env_1", research=AgentRef("agent_r", 3), reviewer=AgentRef("agent_v", 2))

ORDER = SimpleNamespace(
    name="get_order_status",
    description="Look up one order.",
    input_schema={"type": "object", "properties": {"order_id": {"type": "integer"}}},
)


class OrderApi:
    async def call_tool(self, name, arguments):
        return SimpleNamespace(is_error=False, structured_content={"order_id": 1042, "status": "delivered"}, content=[])


def answer(text="Order 1042 was delivered [R1].", sources=("R1",)):
    return {"answer": text, "claims": [{"text": "Order 1042 was delivered.", "source_ids": list(sources)}]}


def review(verdict, fixes=()):
    checks = [{"claim": 1, "verdict": "supported" if verdict == "approve" else "unsupported", "note": ""}]
    return {"verdict": verdict, "checks": checks, "fixes": list(fixes), "summary": f"{verdict}."}


class ScriptedSessions:
    """Plays the agents: each turn runs a script that calls the real tools, as the model would."""

    def __init__(self, research: list, reviewer: list, cost: int | None = 7):
        self.scripts = {"agent_r": list(research), "agent_v": list(reviewer)}
        self.agent_of: dict[str, str] = {}
        self.messages: dict[str, list[str]] = {}
        self.created: list[dict] = []
        self.cost = cost

    async def create_session(self, agent, *, environment_id, title, budget_cents):
        session_id = f"sesn_{len(self.created) + 1}"
        self.created.append({"agent": agent, "environment_id": environment_id, "title": title, "budget": budget_cents})
        self.agent_of[session_id] = agent.id
        self.messages[session_id] = []
        return session_id

    async def run_turn(self, session_id, text, tools):
        self.messages[session_id].append(text)
        by_name = {t.name: t for t in tools}
        script = self.scripts[self.agent_of[session_id]].pop(0)
        result = TurnResult(stop="end_turn")
        for name, args in script:
            try:
                await by_name[name].call(args)
                result.tool_calls.append(name)
            except ToolError:
                result.tool_calls.append(f"{name} (error)")
        return result

    async def cost_cents(self, session_id):
        return self.cost

    def console_url(self, session_id):
        return f"https://console/{session_id}"


def desk(sessions) -> ResearchDesk:
    return ResearchDesk(
        sessions,
        DEPLOYMENT,
        retriever=None,
        mcp=OrderApi(),
        mcp_tools=[ORDER],
        today=date(2026, 12, 31),
        budget_cents=150,
    )


LOOKUP = ("get_order_status", {"order_id": 1042})


async def test_approved_on_the_first_review():
    sessions = ScriptedSessions(
        research=[[LOOKUP, ("submit_answer", answer())]],
        reviewer=[[("submit_review", review("approve"))]],
    )
    result = await desk(sessions).ask("Was order 1042 delivered?")

    assert result.status == "approved"
    assert result.draft.answer == "Order 1042 was delivered [R1]."
    assert [s.id for s in result.sources] == ["R1"]
    assert result.cost_cents == 14
    assert [c["agent"] for c in sessions.created] == [DEPLOYMENT.research, DEPLOYMENT.reviewer]
    assert all(c["budget"] == 150 and c["environment_id"] == "env_1" for c in sessions.created)
    # The reviewer gets the question, the numbered claims and the full text of the cited record.
    (to_reviewer,) = sessions.messages["sesn_2"]
    assert "Was order 1042 delivered?" in to_reviewer
    assert "1. Order 1042 was delivered. [R1]" in to_reviewer
    assert '[R1] get_order_status {"order_id": 1042}' in to_reviewer and '"status": "delivered"' in to_reviewer
    assert "Today's date is 2026-12-31." in sessions.messages["sesn_1"][0]


async def test_sent_back_once_then_approved():
    sessions = ScriptedSessions(
        research=[
            [LOOKUP, ("submit_answer", answer("Delivered, and refundable [R1]."))],
            [("submit_answer", answer())],
        ],
        reviewer=[
            [("submit_review", review("revise", ["Remove 'refundable': R1 says nothing about refunds."]))],
            [("submit_review", review("approve"))],
        ],
    )
    result = await desk(sessions).ask("Was order 1042 delivered?")

    assert result.status == "approved_after_revision"
    assert [r.verdict for r in result.reviews] == ["revise", "approve"]
    assert result.draft.answer == "Order 1042 was delivered [R1]."
    # The fix went back to the same research session, and the revised draft to the same reviewer session.
    assert len(sessions.created) == 2
    assert "Remove 'refundable'" in sessions.messages["sesn_1"][1]
    assert "check that each of your fixes was made" in sessions.messages["sesn_2"][1]


async def test_a_second_revise_goes_out_not_approved():
    sessions = ScriptedSessions(
        research=[[LOOKUP, ("submit_answer", answer())], [("submit_answer", answer())]],
        reviewer=[[("submit_review", review("revise", ["fix A"]))], [("submit_review", review("revise", ["fix B"]))]],
    )
    result = await desk(sessions).ask("q")
    assert result.status == "not_approved"
    assert [r.fixes for r in result.reviews] == [["fix A"], ["fix B"]]
    assert result.draft is not None


async def test_a_rejected_submission_is_fixed_within_the_turn():
    sessions = ScriptedSessions(
        research=[[LOOKUP, ("submit_answer", answer("Delivered [D4].", ["D4"])), ("submit_answer", answer())]],
        reviewer=[[("submit_review", review("approve"))]],
    )
    result = await desk(sessions).ask("q")
    assert result.status == "approved"
    assert result.draft.claims[0].source_ids == ["R1"]


async def test_no_answer_is_a_failure_with_the_reason():
    sessions = ScriptedSessions(research=[[LOOKUP]], reviewer=[])
    result = await desk(sessions).ask("q")
    assert result.status == "failed"
    assert result.draft is None
    assert "did not submit an answer" in result.error
    assert list(result.sessions) == ["research"]


async def test_no_review_is_a_failure():
    sessions = ScriptedSessions(research=[[LOOKUP, ("submit_answer", answer())]], reviewer=[[]], cost=None)
    result = await desk(sessions).ask("q")
    assert result.status == "failed"
    assert "did not submit a review" in result.error
    assert result.draft is not None and result.cost_cents is None


# --- Provisioning --------------------------------------------------------------------


class FakeAgentsApi:
    def __init__(self, fail_on: str | None = None):
        self.stored: dict[str, dict] = {}
        self.calls: list[tuple] = []
        self.fail_on = fail_on

    async def create(self, **spec):
        if spec["name"] == self.fail_on:
            raise RuntimeError("model not available")
        agent_id = f"agent_{len(self.stored) + 1}"
        self.stored[agent_id] = {"version": 1, "spec": spec}
        self.calls.append(("create", spec["name"]))
        return SimpleNamespace(id=agent_id, version=1)

    async def retrieve(self, agent_id):
        return SimpleNamespace(id=agent_id, version=self.stored[agent_id]["version"])

    async def update(self, agent_id, *, version, **spec):
        stored = self.stored[agent_id]
        assert version == stored["version"], "update must pass the version it read"
        if spec != stored["spec"]:
            stored["version"] += 1
            stored["spec"] = spec
        self.calls.append(("update", agent_id))
        return SimpleNamespace(id=agent_id, version=stored["version"])


class FakeProvisionClient:
    def __init__(self, fail_on: str | None = None):
        self.environments_created: list[dict] = []
        agents = FakeAgentsApi(fail_on)

        async def create_environment(**kwargs):
            self.environments_created.append(kwargs)
            return SimpleNamespace(id=f"env_{len(self.environments_created)}")

        self.beta = SimpleNamespace(agents=agents, environments=SimpleNamespace(create=create_environment))


TOOLS = [{"type": "custom", "name": "submit_answer", "input_schema": {"type": "object"}}]


async def test_provision_creates_once_then_updates_in_place(tmp_path):
    client, path, settings = FakeProvisionClient(), tmp_path / ".agents.json", Settings(_env_file=None)

    first, report = await provision(client, settings, research_tools=TOOLS, reviewer_tools=TOOLS, path=path)
    assert report == {"environment": "created", "research": "created", "reviewer": "created"}
    assert client.environments_created == [
        {"name": "researchdesk", "config": {"type": "cloud", "networking": {"type": "limited"}}}
    ]
    spec = client.beta.agents.stored[first.research.id]["spec"]
    assert spec["model"] == {"id": "claude-opus-5-6", "effort": "high"}
    assert client.beta.agents.stored[first.reviewer.id]["spec"]["model"] == {
        "id": "claude-sonnet-5-6",
        "effort": "medium",
    }
    assert json.loads(path.read_text())["research"] == {"id": first.research.id, "version": 1}

    again, report = await provision(client, settings, research_tools=TOOLS, reviewer_tools=TOOLS, path=path)
    assert report == {"environment": "kept", "research": "unchanged", "reviewer": "unchanged"}
    assert again == first and len(client.environments_created) == 1

    changed, report = await provision(
        client, settings, research_tools=[*TOOLS, *TOOLS], reviewer_tools=TOOLS, path=path
    )
    assert report["research"] == "updated" and changed.research.version == 2
    assert Deployment.load(path) == changed


async def test_a_failed_setup_resumes_without_duplicates(tmp_path):
    path, settings = tmp_path / ".agents.json", Settings(_env_file=None)
    failing = FakeProvisionClient(fail_on="ResearchDesk QA Reviewer")
    with pytest.raises(RuntimeError):
        await provision(failing, settings, research_tools=TOOLS, reviewer_tools=TOOLS, path=path)
    assert Deployment.load(path) is None
    saved = json.loads(path.read_text())
    assert saved["environment_id"] == "env_1" and saved["research"]["id"] == "agent_1"

    failing.beta.agents.fail_on = None
    deployment, report = await provision(failing, settings, research_tools=TOOLS, reviewer_tools=TOOLS, path=path)
    assert report == {"environment": "kept", "research": "unchanged", "reviewer": "created"}
    assert len(failing.environments_created) == 1
    assert deployment.research.id == "agent_1"


async def test_progress_events_follow_the_run():
    sessions = ScriptedSessions(
        research=[[LOOKUP, ("submit_answer", answer("Delivered [D9].", ["D9"])), ("submit_answer", answer())], []],
        reviewer=[[("submit_review", review("revise", ["fix"]))]],
    )
    events = []
    await desk(sessions).ask("q", on_event=lambda e: events.append(e.to_dict()))

    stages = [e["stage"] for e in events if e["kind"] == "stage"]
    assert stages == ["research", "review", "revision"]
    assert [e["role"] for e in events if e["kind"] == "session"] == ["research", "reviewer"]
    tools = [(e["role"], e["tool"], e["status"], e.get("detail")) for e in events if e["kind"] == "tool"]
    assert tools[:2] == [
        ("research", "get_order_status", "started", None),
        ("research", "get_order_status", "done", "R1"),
    ]
    # A rejected submission reports its error; the reviewer's call is reported too.
    assert tools[3][:3] == ("research", "submit_answer", "error") and "D9" in tools[3][3]
    assert ("reviewer", "submit_review", "done", None) in tools
