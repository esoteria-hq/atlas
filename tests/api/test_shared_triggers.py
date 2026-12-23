"""Tests for shared inbound-trigger wiring, PagerDuty admission, Mac ambient iMessage, untold Teams
polling, and capabilities coverage."""

from __future__ import annotations

import asyncio
import base64
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, get_args

import pytest

from atlas import config
from atlas.api import (
    ambient_decision,
    device_event_context,
    event_context,
    github_observers,
    graph_event_context,
    graph_observers,
    mac_ambient,
    source_observers,
)
from atlas.connections.reach import Using, reach_by_id
from atlas.devices.devices import Devices, JsonObject
from atlas.harness.agent import Agent
from atlas.integrations import graph_event_bindings, pagerduty_webhooks
from atlas.integrations.microsoft import MICROSOFT_TEAMS_CHAT_SCOPES
from atlas.integrations.providers import Providers
from atlas.integrations.tokens import save_tokens
from atlas.integrations.typesafe import Answers, Question
from atlas.proactive import capabilities, event_messages
from atlas.store import (
    card_headings,
    connections,
    db,
    observations,
    routines,
    sessions,
    source_positions,
    tasks,
)
from tests.fakes.clock import MovableClock
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
NOW_TS = NOW.timestamp()
PD_ROUTE = "a" * 32
PD_SECRET = "s" * 32


class _StubDecider:
    def __init__(self, *, yes: dict[str, float]) -> None:
        self.yes = yes
        self.calls: list[str] = []

    async def decide(
        self,
        model: str,
        state: str,
        questions: dict[str, Question],
        *,
        within: float,
    ) -> Answers:
        self.calls.append(state)
        return Answers(dict(self.yes), {}, model)


class _FakeMacLine:
    def __init__(self, messages: list[dict[str, Any]], names: dict[str, str] | None = None) -> None:
        self.messages = messages
        self.names = names or {}
        self.asks: list[tuple[str, JsonObject]] = []

    async def ask(self, method: str, params: JsonObject) -> JsonObject:
        self.asks.append((method, dict(params)))
        result: JsonObject = {
            "messages": list(self.messages),
            "more": False,
            "searched_from": params.get("after") or "2026-12-18T12:00:00+00:00",
        }
        if self.names:
            result["names"] = dict(self.names)
        return result


@pytest.fixture
def database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[sqlite3.Connection]:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(b"q" * 32).decode())
    mac_ambient.reset()
    with closing(db.connect()) as conn:
        yield conn
    mac_ambient.reset()


def _task_for_observation(
    database: sqlite3.Connection, observation: observations.Observation, *, now: float = NOW_TS
) -> tasks.Task:
    receipt = observations.receive(database, observation, now)
    session_id = f"sess-{receipt.id}"
    sessions.create_session(database, session_id, source="event", model="test", now=now)
    msg_id = sessions.add_message(
        database, session_id, sessions.Message(role="user", content="check"), now=now
    )
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=msg_id,
        instruction="check",
        trigger="event",
        toolset="wake_up",
        owner="eng-1",
        now=now,
    )
    observations.admit(database, receipt.id, task.id)
    database.commit()
    return task


def _agent(database: sqlite3.Connection, fake_openai: FakeOpenAI) -> Agent:
    return Agent(
        database,
        fake_openai.client(),
        language_model=config.language_model(),
        profile="test",
    )


def test_observation_sources_outside_messages_and_pending_pagerduty(
    database: sqlite3.Connection,
) -> None:
    literal_sources = set(get_args(observations.ObservationSource.__value__))
    assert {"github.event", "custom_mcp.changed", "pagerduty.incident"} <= literal_sources
    assert {"github.event", "custom_mcp.changed", "pagerduty.incident"} <= (
        observations.OUTSIDE_MESSAGES
    )

    pd_obs = observations.Observation(
        "pagerduty.incident",
        "",
        "PINC-99",
        f"{PD_ROUTE}:1:ev-1",
        NOW_TS,
        {"provider": "pagerduty", "route": PD_ROUTE, "binding_revision": 1},
    )
    observations.receive(database, pd_obs, NOW_TS)

    pending = observations.pending(database, [], now=NOW_TS)
    assert [(obs.source, obs.resource) for obs in pending] == [("pagerduty.incident", "PINC-99")]

    gh = connections.save_connection(
        database, provider="github", address="octocat", name="Octo", scopes=("repo",), now=NOW_TS
    )
    gh_obs = observations.Observation(
        "github.event", gh.id, "acme/app#42", "v1", NOW_TS, {"repo": "acme/app", "number": 42}
    )
    task = _task_for_observation(database, gh_obs)
    assert observations.woken_by_an_outside_message(database, task.id) is True


def test_headings_for_github_custom_mcp_and_pagerduty() -> None:
    assert card_headings.HOLDING["github.event"] == "Activity in GitHub"
    assert card_headings.HOLDING["custom_mcp.changed"] == "A change in {app}"
    assert card_headings.holds_a_place("Activity in GitHub") is True
    assert card_headings.holds_a_place("A change in Vercel") is True

    def heading(source: observations.ObservationSource, app: str = "Vercel", **ctx: object) -> str:
        obs = observations.Observation(source, "c1", "r1", "v1", NOW_TS, dict(ctx))
        return event_messages.heading_of(obs, app)

    assert (
        heading("github.event", repo="acme/web", number=123, title="Fix checkout")
        == "GitHub: acme/web#123: Fix checkout"
    )
    assert heading("github.event", repo="acme/web", number=123) == "GitHub: acme/web#123"
    assert heading("github.event", repo="acme/web") == "Activity in acme/web"
    assert heading("github.event") == "Activity in GitHub"
    assert heading("custom_mcp.changed", app="Vercel") == "A change in Vercel"
    assert heading("pagerduty.incident") == "An incident changed in PagerDuty"


def test_ambient_decision_covers_new_sources_and_skips_routine_owned_pagerduty(
    database: sqlite3.Connection,
) -> None:
    assert {"github.event", "pagerduty.incident", "google.chat", "custom_mcp.changed"} <= (
        ambient_decision.DECIDED
    )
    using = Using(database, Providers(), MovableClock(NOW))

    ambient_pd = observations.Observation(
        "pagerduty.incident",
        "",
        "PINC-AMBIENT",
        f"{PD_ROUTE}:1:ev-ambient",
        NOW_TS,
        {"provider": "pagerduty", "event": {"title": "API 5xx spike"}},
    )
    ambient_receipt = observations.receive(database, ambient_pd, NOW_TS)

    routine = routines.save(
        database,
        routine_id=None,
        name="PD Triage",
        instruction="Triage PagerDuty incidents",
        schedule=None,
        timezone="UTC",
        enabled=True,
        next_at=None,
        now=NOW_TS,
        trigger_json=json.dumps(
            {"kind": "event", "source": "pagerduty.incident", "connection_id": ""}
        ),
    )
    owned_pd = observations.Observation(
        "pagerduty.incident",
        "",
        "PINC-OWNED",
        f"{PD_ROUTE}:1:ev-owned",
        NOW_TS,
        {"provider": "pagerduty", "routine_id": routine.id},
    )
    owned_receipt = observations.receive(database, owned_pd, NOW_TS)

    gh_obs = observations.Observation(
        "github.event", "gh-1", "acme/web#7", "v1", NOW_TS, {"repo": "acme/web", "number": 7}
    )
    gh_receipt = observations.receive(database, gh_obs, NOW_TS)
    gchat_obs = observations.Observation(
        "google.chat", "g-1", "spaces/S1/messages/1", "v1", NOW_TS, {"text": "FYI bot notice"}
    )
    gchat_receipt = observations.receive(database, gchat_obs, NOW_TS)
    mcp_obs = observations.Observation(
        "custom_mcp.changed", "mcp-1", "dep-1", "v1", NOW_TS, {"status": "ready"}
    )
    mcp_receipt = observations.receive(database, mcp_obs, NOW_TS)

    decider = _StubDecider(yes={"nothing_to_act_on": 0.95})
    asyncio.run(
        ambient_decision.check(using, decider, [ambient_pd, owned_pd, gh_obs, gchat_obs, mcp_obs])
    )

    assert len(decider.calls) == 4
    assert observations.stage(database, ambient_receipt.id) == "cancelled"
    assert observations.stage(database, gh_receipt.id) == "cancelled"
    assert observations.stage(database, gchat_receipt.id) == "cancelled"
    assert observations.stage(database, mcp_receipt.id) == "cancelled"
    assert observations.stage(database, owned_receipt.id) == "pending"


def test_event_context_and_pagerduty_admission(
    database: sqlite3.Connection, fake_openai: FakeOpenAI
) -> None:
    assert any(
        name == "github" and collector is github_observers.collect
        for name, collector in source_observers._COLLECTORS  # pyright: ignore[reportPrivateUsage] - verify collector registration contract
    )

    clock = MovableClock(NOW)
    using = Using(database, Providers(), clock)
    agent = _agent(database, fake_openai)

    gh = connections.save_connection(
        database, provider="github", address="octocat", name="Octo", scopes=("repo",), now=NOW_TS
    )
    google = connections.save_connection(
        database, provider="google", address="maya@acme.com", name="Maya", scopes=(), now=NOW_TS
    )
    mcp = connections.save_connection(
        database,
        provider="custom_mcp",
        address="https://mcp.example",
        name="Vercel",
        scopes=(),
        now=NOW_TS,
    )

    cases: tuple[tuple[observations.ObservationSource, str, str], ...] = (
        ("github.event", gh.id, "acme/web#12"),
        ("google.chat", google.id, "spaces/AAA/messages/1"),
        ("custom_mcp.changed", mcp.id, "deploy-1"),
    )
    for source, conn_id, resource in cases:
        obs = observations.Observation(
            source, conn_id, resource, "v1", NOW_TS, {"complete_history": False}
        )
        task = _task_for_observation(database, obs)
        assert event_context.uses_connected_account(obs) is True
        assert asyncio.run(event_context.prepare(agent, using, task, None)) is True

    routine = routines.save(
        database,
        routine_id=None,
        name="PD Triage",
        instruction="Triage incidents",
        schedule=None,
        timezone="UTC",
        enabled=True,
        next_at=None,
        now=NOW_TS,
        trigger_json=json.dumps({"kind": "event", "source": "pagerduty.incident"}),
    )
    pagerduty_webhooks.save(
        PD_ROUTE, pagerduty_webhooks.Binding(routine.id, generation=1, secrets=(PD_SECRET,))
    )
    pd_obs = observations.Observation(
        "pagerduty.incident",
        "",
        "PINC-1",
        f"{PD_ROUTE}:1:ev-1",
        NOW_TS,
        {"route": PD_ROUTE, "binding_revision": 1, "routine_id": routine.id},
    )
    assert event_context.uses_connected_account(pd_obs) is False
    pd_receipt = observations.receive(database, pd_obs, NOW_TS)
    source_observers._admit_one(agent, using, None, pd_obs)  # pyright: ignore[reportPrivateUsage] - admission path test
    assert observations.stage(database, pd_receipt.id) == "admitted"

    pd_task = _task_for_observation(
        database,
        observations.Observation(
            "pagerduty.incident",
            "",
            "PINC-2",
            f"{PD_ROUTE}:1:ev-2",
            NOW_TS,
            {"route": PD_ROUTE, "binding_revision": 1, "routine_id": routine.id},
        ),
    )
    assert asyncio.run(event_context.prepare(agent, using, pd_task, None)) is True

    pagerduty_webhooks.save(
        PD_ROUTE, pagerduty_webhooks.Binding(routine.id, generation=2, secrets=(PD_SECRET,))
    )
    stale_pd = observations.Observation(
        "pagerduty.incident",
        "",
        "PINC-STALE",
        f"{PD_ROUTE}:1:ev-stale",
        NOW_TS,
        {"route": PD_ROUTE, "binding_revision": 1, "routine_id": routine.id},
    )
    stale_receipt = observations.receive(database, stale_pd, NOW_TS)
    source_observers._admit_one(agent, using, None, stale_pd)  # pyright: ignore[reportPrivateUsage] - admission path test
    assert observations.stage(database, stale_receipt.id) == "cancelled"
    assert asyncio.run(event_context.prepare(agent, using, pd_task, None)) is False


def _imessage(
    sent: datetime,
    text: str,
    guid: str,
    *,
    from_me: bool = False,
) -> dict[str, Any]:
    return {
        "chat_id": "42",
        "chat": "+15551234567",
        "sender": "me" if from_me else "+15551234567",
        "from_me": from_me,
        "sent": sent.isoformat(),
        "text": text,
        "guid": guid,
    }


def test_mac_ambient_imessage_polls_groups_and_passes_device_event_context(
    database: sqlite3.Connection, fake_openai: FakeOpenAI
) -> None:
    clock = MovableClock(NOW)
    devices = Devices(database, clock=clock)
    line = _FakeMacLine(
        messages=[_imessage(NOW - timedelta(minutes=5), "Old history message", "G-OLD")]
    )
    attached = devices.attach(
        "mac-1", name="Maya's Mac", platform="macos", connectors=["imessage"], line=line
    )
    using = Using(database, Providers(), clock)

    # First pass establishes backlog guard without asking the Mac or emitting old messages.
    asyncio.run(mac_ambient.collect(using, devices))
    assert line.asks == []
    assert observations.pending(database, [], now=clock().timestamp()) == []

    # Second pass before READ_EVERY does nothing.
    clock.now = NOW + timedelta(seconds=60)
    asyncio.run(mac_ambient.collect(using, devices))
    assert line.asks == []

    # After READ_EVERY, incoming messages are grouped per chat and from_me is ignored.
    clock.now = NOW + timedelta(seconds=mac_ambient.READ_EVERY + 5)
    line.messages = [
        _imessage(NOW + timedelta(seconds=30), "Hey, are we still on?", "G-1"),
        _imessage(NOW + timedelta(seconds=90), "Can push to 4pm if easier.", "G-2"),
        _imessage(NOW + timedelta(seconds=120), "My own reply", "G-ME", from_me=True),
    ]
    line.names = {"+15551234567": "Priya"}
    asyncio.run(mac_ambient.collect(using, devices))

    assert len(line.asks) == 1 and line.asks[0][0] == "imessage.search"
    pending = observations.pending(database, [], now=clock().timestamp())
    assert len(pending) == 1
    obs = pending[0]
    assert (obs.source, obs.connection_id, obs.resource, obs.version) == (
        "device.imessage",
        "device:mac-1",
        "42",
        "ambient:G-2",
    )
    assert obs.context["ambient"] is True and obs.context["untrusted_message"] is True
    assert obs.context["sender"] == "+15551234567" and obs.context["sender_name"] == "Priya"
    text = str(obs.context["text"])
    assert "Hey, are we still on?" in text and "Can push to 4pm if easier." in text
    assert "My own reply" not in text

    assert device_event_context.current(database, obs) is True
    assert device_event_context.online(devices, obs) is True

    task = _task_for_observation(database, obs, now=clock.now.timestamp())
    fresh = asyncio.run(device_event_context.read(using, task, obs, devices))
    assert fresh.context["ambient"] is True and fresh.context["chat_id"] == "42"

    # Switching iMessage off invalidates current() and causes read() to refuse.
    devices.switched(attached, [])
    assert device_event_context.current(database, obs) is False
    assert device_event_context.online(devices, obs) is False
    assert (
        asyncio.run(event_context.prepare(_agent(database, fake_openai), using, task, devices))
        is False
    )


def test_untold_teams_polls_incrementally_and_passes_graph_fresh_read(
    database: sqlite3.Connection,
) -> None:
    clock = MovableClock(NOW)
    ms = connections.save_connection(
        database,
        provider="microsoft",
        address="dana@contoso.com",
        name="Dana",
        scopes=MICROSOFT_TEAMS_CHAT_SCOPES,
        now=NOW_TS,
    )
    fake = FakeMicrosoft(clock)
    save_tokens(ms.id, fake.signed_in("dana@contoso.com"))

    fake.answer("GET", "/me", {"id": "user-dana"})
    fake.answer("GET", "/me/chats", {"value": [{"id": "chat-1", "topic": "Pilot deal"}]})
    old_msg = {
        "id": "m-old",
        "from": {"user": {"id": "user-priya", "displayName": "Priya"}},
        "body": {"content": "Earlier message"},
    }
    fake.answer("GET", "/chats/chat-1/messages", {"value": [old_msg]})

    using = Using(database, Providers(fake.provider()), clock)
    reach = reach_by_id(using, ms.id)
    assert reach is not None

    # First pass baselines existing messages with 0 observations and schedules 5-min cadence.
    asyncio.run(graph_observers.collect(reach))
    pos = source_positions.find(database, ms.id, graph_observers.UNTOLD_TEAMS_KEY)
    assert pos is not None
    assert pos.next_at == pytest.approx(NOW_TS + graph_observers.UNTOLD_TEAMS_EVERY)
    assert observations.pending(database, [ms.id], now=clock().timestamp()) == []

    # Before 5 minutes pass, nothing is polled again.
    clock.now = NOW + timedelta(minutes=2)
    new_msg = {
        "id": "m-new",
        "from": {"user": {"id": "user-priya", "displayName": "Priya"}},
        "body": {"content": "Can we finalize pricing today?"},
    }
    own_msg = {
        "id": "m-own",
        "from": {"user": {"id": "user-dana", "displayName": "Dana"}},
        "body": {"content": "Sending over now."},
    }
    fake.answer("GET", "/chats/chat-1/messages", {"value": [own_msg, new_msg, old_msg]})
    fake.answer("GET", "/chats/chat-1/messages/m-new", new_msg)
    asyncio.run(graph_observers.collect(reach))
    assert observations.pending(database, [ms.id], now=clock().timestamp()) == []

    # After 5 minutes, new messages emit graph.teams observations and pass fresh read.
    clock.now = NOW + timedelta(minutes=6)
    asyncio.run(graph_observers.collect(reach))
    pending = observations.pending(database, [ms.id], now=clock().timestamp())
    by_resource = {obs.resource: obs for obs in pending}
    assert "chats/chat-1/messages/m-new" in by_resource
    assert "chats/chat-1/messages/m-own" in by_resource
    assert by_resource["chats/chat-1/messages/m-new"].context["from_user"] is False
    assert by_resource["chats/chat-1/messages/m-own"].context["from_user"] is True

    teams_obs = by_resource["chats/chat-1/messages/m-new"]
    assert teams_obs.source == "graph.teams"
    assert teams_obs.context["route"] == graph_observers.UNTOLD_TEAMS
    assert graph_event_context.bound(database, teams_obs) is True

    task = _task_for_observation(database, teams_obs, now=clock.now.timestamp())
    fresh = asyncio.run(graph_event_context.read(using, task, teams_obs, None))
    assert fresh.context["current_message"]["id"] == "m-new"

    # Once a Teams webhook binding exists, untold polling no longer runs.
    graph_event_bindings.save(
        "f" * 32,
        graph_event_bindings.Binding(
            connection_id=ms.id,
            resource="chats/chat-1/messages",
            product="teams",
            subscription_id="sub-1",
            client_state="x" * 32,
            revision=1,
            notification_url="https://atlas.example/events/graph/" + "f" * 32,
            expires_at=NOW_TS + 7200,
            tenant_id="tenant-1",
        ),
    )
    assert config.proactivity_settings().enabled is True
    assert any(
        bound.product == "teams" for _route, bound in graph_event_bindings.for_connection(ms.id)
    )


def test_capabilities_github_read_product_and_opt_in_custom_mcp_rounds(
    database: sqlite3.Connection,
) -> None:
    assert capabilities.read_product("github.event", "github") == "Repositories"

    default_mcp = connections.save_connection(
        database,
        provider="custom_mcp",
        address="https://vercel.example/mcp",
        name="Vercel",
        scopes=(),
        now=NOW_TS,
    )
    assert capabilities.round_products(database, default_mcp) == ()

    opt_in_saved = connections.save_connection(
        database,
        provider="custom_mcp",
        address="https://vercel-optin.example/mcp",
        name="Vercel Prod",
        scopes=(),
        now=NOW_TS,
    )
    opt_in_mcp = connections.save_settings(database, opt_in_saved.id, {"round_reads": "true"})
    assert opt_in_mcp is not None
    assert capabilities.round_products(database, opt_in_mcp) == ("Vercel Prod",)
