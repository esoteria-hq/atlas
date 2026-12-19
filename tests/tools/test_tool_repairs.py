"""Tool-call error redirects, lenient argument repairs, and clone Subagent Skill hygiene."""

import asyncio
import json
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, cast

import pytest

from atlas.apps import App
from atlas.connections.reach import Reach
from atlas.connections.slack_finds import Finds
from atlas.connections.slack_searches import Found, FoundMessage, Wanted
from atlas.integrations.app_actions import AppAction
from atlas.integrations.salesforce_catalogue import operations as salesforce_operations
from atlas.integrations.slack_web import SlackChannel, SlackPerson
from atlas.memory.store import MemoryStore
from atlas.store import sessions, tasks
from atlas.store.connections import Connection
from atlas.tools import apps_api, file_tools, slack
from atlas.tools.call_refusals import call_refusal
from atlas.tools.registry import DecisionContext, JsonObject, RunContext, ToolContext, definitions
from atlas.tools.subagent_types import offered_in
from atlas.tools.tool_context import CatalogContext
from atlas.workspace import Workspace

NOW = 1_791_558_000.0


def _connection(
    connection_id: str,
    provider: str,
    address: str,
    *,
    workspace_name: str | None = None,
) -> Connection:
    workspace = Workspace("T0ACME", workspace_name, "acme") if workspace_name else None
    return Connection(
        id=connection_id,
        provider=provider,
        address=address,
        name=address,
        scopes=(),
        state="connected",
        problem=None,
        connected_at=NOW,
        workspace=workspace,
    )


def _context(
    database: sqlite3.Connection,
    *,
    toolset: str = "chat",
    subagent_type: str | None = None,
) -> ToolContext:
    session_id = uuid.uuid4().hex
    sessions.create_session(database, session_id, source="chat", model="gpt-6-luna", now=NOW)
    message_id = sessions.add_message(database, session_id, sessions.Message("user", "Go"), now=NOW)
    parent_id: str | None = None
    if subagent_type is not None:
        parent = tasks.begin(
            database,
            session_id=session_id,
            message_id=message_id,
            instruction="Go",
            trigger="chat",
            toolset="chat",
            owner="runner",
            now=NOW,
        )
        parent_id = parent.id
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=message_id,
        instruction="Go",
        trigger="job" if parent_id else "chat",
        toolset="child" if parent_id else toolset,
        owner="runner",
        now=NOW,
        parent_id=parent_id,
        subagent_type=subagent_type,
    )

    async def authorize(_name: str, _arguments: JsonObject, _context: ToolContext) -> str | None:
        return None

    return ToolContext(
        session_id=session_id,
        memory=MemoryStore(),
        database=database,
        clock=lambda: datetime.fromtimestamp(NOW, UTC),
        run_state=RunContext(trigger=task.trigger, tool_call_id="call-1", task=task),
        catalog=CatalogContext(offered=frozenset({"Read", "SearchFiles"})),
        decision=DecisionContext(authorize=authorize),
    )


@dataclass
class _FakeReach:
    connection: Connection
    runner: Any = None

    @property
    def account(self) -> str:
        return self.connection.address

    def apps(self) -> Any:
        return self.runner


class _RecordingAppsRunner:
    def __init__(self, response: dict[str, Any]) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self._response = response

    async def waits_on_card(
        self, _reach: Reach, _action_id: str, _arguments: dict[str, Any]
    ) -> bool:
        return False

    async def run(self, _reach: Reach, action_id: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.calls.append((action_id, arguments))
        return self._response


def _salesforce_actions() -> list[AppAction]:
    return [op.action() for op in salesforce_operations().values()]


def _patch_slack_reach(monkeypatch: pytest.MonkeyPatch, reach: Reach) -> None:
    def fake_reachable(_ctx: ToolContext, _kind: str) -> list[Reach]:
        return [reach]

    monkeypatch.setattr(slack, "reachable_from", fake_reachable)


def _patch_salesforce_reach(monkeypatch: pytest.MonkeyPatch, reach: Reach) -> None:
    def fake_connection(_ctx: ToolContext, _app: App, _conn: str | None) -> Reach:
        return reach

    def fake_unasked(_ctx: ToolContext, _app: App, _action: str) -> str | None:
        return None

    async def fake_actions(_reach: Reach) -> list[AppAction]:
        return _salesforce_actions()

    monkeypatch.setattr(apps_api, "app_connection", fake_connection)
    monkeypatch.setattr(apps_api, "unasked", fake_unasked)
    monkeypatch.setattr(apps_api.app_actions, "actions", fake_actions)


def test_search_files_missing_pattern_redirects_to_search_connected_files(
    database_in_memory: sqlite3.Connection,
) -> None:
    ctx = _context(database_in_memory)

    result = json.loads(
        asyncio.run(file_tools.search_files({"words": "roadmap", "type": "doc"}, ctx))
    )

    error = result["error"]
    assert "pattern is required" in error
    assert "SearchConnectedFiles" in error
    assert "apps" in error
    assert "GetDynamicTools" in error
    assert "Google Drive" in error and "OneDrive" in error


def test_search_files_without_cloud_computer_redirects_to_search_connected_files(
    database_in_memory: sqlite3.Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(file_tools, "cloud_computer_configured", lambda: False)
    ctx = _context(database_in_memory)

    result = json.loads(
        asyncio.run(file_tools.search_files({"pattern": "budget", "path": "~/"}, ctx))
    )

    error = result["error"]
    assert "Atlas has no cloud computer here" in error
    assert "SearchConnectedFiles" in error
    assert "apps" in error
    assert "GetDynamicTools" in error
    assert "Google Drive" in error and "OneDrive" in error


def test_read_without_cloud_computer_keeps_exact_error_without_search_redirect(
    database_in_memory: sqlite3.Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(file_tools, "cloud_computer_configured", lambda: False)
    ctx = _context(database_in_memory)

    result = json.loads(asyncio.run(file_tools.read({"path": "~/notes.txt"}, ctx)))

    assert result == {
        "error": "~/notes.txt isn't one of Atlas's files. Atlas has no cloud computer here, so its"
        " only files are in saved/ and notepad/."
    }


def test_search_files_in_financial_run_stays_sealed_to_saved(
    database_in_memory: sqlite3.Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(file_tools, "cloud_computer_configured", lambda: True)
    ctx = _context(database_in_memory, toolset="financial")

    result = json.loads(
        asyncio.run(file_tools.search_files({"pattern": "revenue", "path": "~/"}, ctx))
    )

    assert result == {"error": "A money check opens only its saved results: give a path in saved/."}


def test_slack_search_accepts_query_alias_and_uses_it_for_saved_whole_title(
    database_in_memory: sqlite3.Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ctx = _context(database_in_memory)
    fake_reach = cast(
        Reach,
        _FakeReach(_connection("conn-slack", "slack", "priya@acme.com", workspace_name="Acme")),
    )
    seen: list[Wanted] = []

    async def fake_search(reach: Reach, wanted: Wanted, limit: int) -> tuple[Reach, Found | str]:
        seen.append(wanted)
        msg = FoundMessage(
            channel="#acme-deal",
            channel_id="C0DEAL",
            shared=False,
            author="Raj Patel",
            at=datetime.fromtimestamp(NOW, UTC),
            text="Pricing terms. " * 1_000,
            ts="1791558000.000100",
            thread_ts=None,
            files=[],
            link="https://acme.slack.com/archives/C0DEAL/p1791558000000100",
            by_the_user=False,
        )
        return reach, Found(messages=[msg], total=1)

    _patch_slack_reach(monkeypatch, fake_reach)
    monkeypatch.setattr(slack, "_search", fake_search)

    by_query = json.loads(asyncio.run(slack.slack_search({"query": "pricing"}, ctx)))
    by_both = json.loads(
        asyncio.run(slack.slack_search({"words": "renewal", "query": "pricing"}, ctx))
    )

    assert seen == [Wanted(words="pricing"), Wanted(words="renewal")]
    assert by_query["saved_as"].startswith("saved/slack-search-pricing-")
    assert by_both["saved_as"].startswith("saved/slack-search-renewal-")


@pytest.mark.parametrize(("arg_name", "value"), [("query", "acme"), ("name", "Raj")])
def test_slack_find_searches_both_people_and_channels_for_query_or_name(
    database_in_memory: sqlite3.Connection,
    monkeypatch: pytest.MonkeyPatch,
    arg_name: str,
    value: str,
) -> None:
    ctx = _context(database_in_memory)
    fake_reach = cast(
        Reach,
        _FakeReach(_connection("conn-slack", "slack", "priya@acme.com", workspace_name="Acme")),
    )
    asked_people: list[str] = []
    asked_channels: list[str] = []

    async def fake_find_people(_reach: Reach, query: str, *, limit: int) -> Finds[SlackPerson]:
        asked_people.append(query)
        return Finds(
            [
                SlackPerson(
                    member_id="U0RAJ",
                    name="Raj Patel",
                    display_name="raj",
                    handle="raj",
                    title="VP",
                    email="raj@acme.com",
                    timezone="UTC",
                    deleted=False,
                    bot=False,
                )
            ]
        )

    async def fake_find_channels(_reach: Reach, query: str, *, limit: int) -> Finds[SlackChannel]:
        asked_channels.append(query)
        return Finds(
            [
                SlackChannel(
                    channel_id="C0DEAL",
                    name="acme-deal",
                    kind="channel",
                    private=False,
                    shared=False,
                    members=5,
                )
            ]
        )

    _patch_slack_reach(monkeypatch, fake_reach)
    monkeypatch.setattr(slack.slack_finds, "find_people", fake_find_people)
    monkeypatch.setattr(slack.slack_finds, "find_channels", fake_find_channels)

    result = json.loads(asyncio.run(slack.slack_find({arg_name: value}, ctx)))

    assert asked_people == [value]
    assert asked_channels == [value]
    assert len(result["people"]) == 1
    assert len(result["channels"]) == 1
    assert result["message"] == "Found 1 person and 1 channel."


def test_slack_find_without_any_argument_lists_channels(
    database_in_memory: sqlite3.Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ctx = _context(database_in_memory)
    fake_reach = cast(Reach, _FakeReach(_connection("conn-slack", "slack", "Esoteria")))
    asked_channels: list[str] = []

    async def fake_find_channels(_reach: Reach, query: str, *, limit: int) -> Finds[SlackChannel]:
        asked_channels.append(query)
        return Finds(
            [
                SlackChannel(
                    channel_id="C_TAX",
                    name="tax-updates",
                    kind="channel",
                    private=False,
                    shared=False,
                    members=4,
                )
            ]
        )

    _patch_slack_reach(monkeypatch, fake_reach)
    monkeypatch.setattr(slack.slack_finds, "find_channels", fake_find_channels)

    result = json.loads(asyncio.run(slack.slack_find({}, ctx)))

    assert asked_channels == ["*"]
    assert result["channels"][0]["channel_id"] == "C_TAX"
    assert result["channels"][0]["name"] == "#tax-updates"


@pytest.mark.parametrize("wildcard", ["*", "all", ""])
def test_find_channels_and_people_accept_wildcards(wildcard: str) -> None:
    from atlas.connections import slack_finds
    from atlas.integrations.slack_web import SlackChannel, SlackPerson

    channels = [
        SlackChannel("C_TAX", "tax-updates", "channel", False, False, members=4),
        SlackChannel("ch_data_ops", "data-ops", "channel", False, False, members=6),
    ]
    people = [
        SlackPerson("U1", "Alice", "alice", "alice", "Eng", "alice@acme.com", "UTC", False, False),
        SlackPerson("U2", "Bot", "bot", "bot", "", "", "UTC", False, True),
    ]

    class _FakeSlackClient:
        async def channels(
            self, _reach: object, *, cursor: str = ""
        ) -> tuple[list[SlackChannel], str]:
            return (channels if not cursor else []), ""

        async def people(
            self, _reach: object, *, cursor: str = ""
        ) -> tuple[list[SlackPerson], str]:
            return (people if not cursor else []), ""

    class _StubReach:
        def now(self) -> float:
            return 0.0

        def slack(self) -> _FakeSlackClient:
            return _FakeSlackClient()

    reach = cast(Reach, _StubReach())
    found_ch = asyncio.run(slack_finds.find_channels(reach, wildcard, limit=10))
    found_ppl = asyncio.run(slack_finds.find_people(reach, wildcard, limit=10))

    assert [c.channel_id for c in found_ch.found] == ["C_TAX", "ch_data_ops"]
    assert [p.member_id for p in found_ppl.found] == ["U1"]


def test_run_app_action_wraps_flat_salesforce_parameters_into_parameters_object(
    database_in_memory: sqlite3.Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ctx = _context(database_in_memory)
    runner = _RecordingAppsRunner({"name": "Contact", "fields": []})
    fake_reach = cast(
        Reach,
        _FakeReach(
            _connection("conn-sf", "salesforce", "priya@acme.com"),
            runner=runner,
        ),
    )
    _patch_salesforce_reach(monkeypatch, fake_reach)

    result = json.loads(
        asyncio.run(
            apps_api.apps_api_call(
                {
                    "app": "salesforce",
                    "action": "describe_object",
                    "arguments": {"object": "Contact"},
                },
                ctx,
            )
        )
    )

    assert "error" not in result
    assert runner.calls == [("describe_object", {"parameters": {"object": "Contact"}})]


def test_run_app_action_wraps_flat_parameters_while_preserving_top_level_body(
    database_in_memory: sqlite3.Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ctx = _context(database_in_memory)
    runner = _RecordingAppsRunner({"id": "003ABC", "success": True})
    fake_reach = cast(
        Reach,
        _FakeReach(
            _connection("conn-sf", "salesforce", "priya@acme.com"),
            runner=runner,
        ),
    )
    proposed: list[dict[str, Any]] = []

    def fake_propose(
        _name: str,
        call: dict[str, Any],
        _context: ToolContext,
        **_kwargs: Any,
    ) -> str:
        proposed.append(call)
        return json.dumps({"approval_id": "card-1"})

    _patch_salesforce_reach(monkeypatch, fake_reach)
    monkeypatch.setattr(apps_api, "propose", fake_propose)

    result = json.loads(
        asyncio.run(
            apps_api.apps_api_call(
                {
                    "app": "salesforce",
                    "action": "record_create",
                    "arguments": {"object": "Contact", "body": {"LastName": "Lee"}},
                },
                ctx,
            )
        )
    )

    assert result == {"approval_id": "card-1"}
    assert len(proposed) == 1
    assert proposed[0]["arguments"] == {
        "body": {"LastName": "Lee"},
        "parameters": {"object": "Contact"},
    }


def test_run_app_action_does_not_wrap_empty_or_unrelated_arguments(
    database_in_memory: sqlite3.Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ctx = _context(database_in_memory)
    runner = _RecordingAppsRunner({})
    fake_reach = cast(
        Reach,
        _FakeReach(
            _connection("conn-sf", "salesforce", "priya@acme.com"),
            runner=runner,
        ),
    )
    _patch_salesforce_reach(monkeypatch, fake_reach)

    empty = json.loads(
        asyncio.run(
            apps_api.apps_api_call(
                {"app": "salesforce", "action": "describe_object", "arguments": {}},
                ctx,
            )
        )
    )
    bogus = json.loads(
        asyncio.run(
            apps_api.apps_api_call(
                {"app": "salesforce", "action": "describe_object", "arguments": {"bogus": 1}},
                ctx,
            )
        )
    )
    excluded = json.loads(
        asyncio.run(
            apps_api.apps_api_call(
                {
                    "app": "salesforce",
                    "action": "describe_object",
                    "arguments": {"object": "PermissionSet"},
                },
                ctx,
            )
        )
    )

    assert "'parameters' is a required property" in empty["error"]
    assert "has no parameter bogus" in bogus["error"]
    assert "outside Atlas's sales access" in excluded["error"]
    assert runner.calls == []


def test_clone_descriptions_warn_about_skill_restriction() -> None:
    clone_desc = offered_in("chat")["clone"]
    task_desc = next(tool for tool in definitions("chat") if tool["name"] == "Task")["description"]

    for text in (clone_desc, task_desc):
        assert "Skill" in text
        assert "knowledgeWork" in text
        assert "before spawning clone" in text.lower() or "load" in text.lower()


@pytest.mark.parametrize("tool_name", ["Skill", "UpdateMemory"])
def test_clone_refusal_instructs_subagent_to_continue_without_aborting(
    database_in_memory: sqlite3.Connection,
    tool_name: str,
) -> None:
    ctx = _context(database_in_memory, subagent_type="clone")

    refusal = call_refusal(ctx, tool_name)

    assert refusal is not None
    assert f"{tool_name} is not permitted for a clone Subagent:" in refusal
    assert "not abort" in refusal.lower() or "without aborting" in refusal.lower()
    assert "continue" in refusal.lower()
    assert "available tools" in refusal.lower()
