"""The lost-Slack seed tries one real send on synthetic Slack, which Slack's refused sign-in turns
back to waiting, and holds no run."""

import json
import runpy
import sys
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.api import auth
from atlas.approvals.checked_sends import LANDS_WITHIN
from atlas.store import approvals, lost_access
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_slack import FakeSlack, SlackWorkspace
from tests.waits import until

type Json = dict[str, Any]
SKILL = Path(__file__).resolve().parents[2] / ".claude/skills/verify-atlas"
WORKSPACE = SlackWorkspace("T0NORTHWIND", "Northwind", "northwind")


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True, "look_every": 0.01}


def test_lost_slack_seed_is_turned_back_at_the_provider_and_raises_its_real_connection_card(
    client: TestClient,
    rpc: Rpc,
    fake_slack: FakeSlack,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(sys, "path", [str(SKILL), *sys.path])
    seed = SKILL / "seed-world.py"
    monkeypatch.setattr(sys, "argv", [str(seed)])
    runpy.run_path(str(seed), run_name="__main__")
    capsys.readouterr()
    engine = runpy.run_path(str(SKILL / "productivity-engine.py"))
    fixture = engine["Fixture"]()
    fixture.slack = fake_slack
    engine["verification_routes"](client.app, fixture)
    lost = runpy.run_path(str(SKILL / "seed-lost-slack.py"))

    auth.save_token("dev")
    result = lost["seed"](rpc.call, client, token="dev")
    connection = next(
        c for c in rpc.call("connection.list")["connections"] if c["id"] == result["connection_id"]
    )
    assert connection["provider"] == "slack"
    assert connection["workspace"]["address"] == "northwind.slack.com"
    assert connection["state"] == "needs_reconnect"
    assert connection["id"] != "seeded-connection"
    cards = rpc.call("approval.list")["cards"]
    targets = [card for card in cards if card["id"] in result["approval_ids"]]
    assert {(card["summary"], card["status"]) for card in targets} == {
        ("Slack to #deals: Acme pilot update", "pending"),
        ("Slack to #deals: Globex renewal note", "pending"),
    }
    [returned] = [card for card in targets if card["id"] == result["returned_id"]]
    assert returned["lifecycle"]["failed_before"]["connection_id"] == connection["id"]
    assert [
        card["lifecycle"]["failed_before"] for card in targets if card["id"] != returned["id"]
    ] == [None]
    with closing(connect()) as database:
        stored = [approvals.find_card(database, card["id"]) for card in targets]
        assert {card.connection_id for card in stored if card} == {connection["id"]}
    assert [call.form["text"] for call in fake_slack.calls("chat.postMessage")] == [
        "Globex renewal: terms sent to Marcus."
    ]
    evidence = client.get("/verification/evidence", headers={"Authorization": "Bearer dev"}).json()
    assert evidence["slack"]["posts"] == []
    assert evidence["slack"]["refusal"] == "token_revoked"
    assert len(evidence["slack"]["post_attempts"]) == 1
    assert not any(
        secret in json.dumps(evidence["slack"]) for secret in ("Bearer", "xoxe", "secret")
    )

    def reconnect_cards() -> list[Json]:
        return [
            card
            for card in rpc.call("execution.list")["cards"]
            if card.get("origin") == {"kind": "connection", "id": connection["id"]}
        ]

    until(lambda: bool(reconnect_cards()))
    [stuck] = reconnect_cards()
    assert stuck["stuck"]["fix"] == "connect"
    assert stuck["stuck"]["connector"] == "slack"
    assert not [
        task
        for task in rpc.call("task.list")["tasks"]
        if task.get("wait_reason") == lost_access.HELD
    ]


def test_lost_slack_reconnect_brings_the_same_connection_back_and_a_fresh_yes_posts_once(
    client: TestClient,
    rpc: Rpc,
    fake_slack: FakeSlack,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(sys, "path", [str(SKILL), *sys.path])
    seed = SKILL / "seed-world.py"
    monkeypatch.setattr(sys, "argv", [str(seed)])
    runpy.run_path(str(seed), run_name="__main__")
    capsys.readouterr()
    engine = runpy.run_path(str(SKILL / "productivity-engine.py"))
    fixture = engine["Fixture"]()
    fixture.slack = fake_slack
    engine["verification_routes"](client.app, fixture)
    lost = runpy.run_path(str(SKILL / "seed-lost-slack.py"))
    auth.save_token("dev")
    result = lost["seed"](rpc.call, client, token="dev")
    clock.now = clock.now + LANDS_WITHIN

    back = lost["reconnect"](rpc.call, client, token="dev")

    assert back == {"connection_id": result["connection_id"], "state": "connected"}

    def returned() -> Json:
        cards = rpc.call("approval.list", {"include_recent": True})["cards"]
        return next(card for card in cards if card["id"] == result["returned_id"])

    assert returned()["lifecycle"]["failed_before"]["connection_id"] == result["connection_id"]
    rpc.call(
        "approval.decide",
        {
            "approval_id": result["returned_id"],
            "decision": "approve",
            "expected_revision": returned()["content_revision"],
        },
    )
    until(lambda: returned()["status"] == "sent")
    assert [post.text for post in fake_slack.content(WORKSPACE).posts] == [
        "Globex renewal: terms sent to Marcus."
    ]


def test_lost_slack_chat_seed_drafts_in_a_chat_whose_send_is_turned_back_under_a_connect_card(
    client: TestClient,
    rpc: Rpc,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "path", [str(SKILL), *sys.path])
    engine = runpy.run_path(str(SKILL / "productivity-engine.py"))
    fixture = engine["Fixture"]()
    fixture.slack, fixture.model = fake_slack, fake_openai
    engine["verification_routes"](client.app, fixture)
    lost = runpy.run_path(str(SKILL / "seed-lost-slack.py"))
    auth.save_token("dev")

    result = lost["chat"](rpc.call, client, "verify chat lost slack", token="dev")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "verify chat lost slack")
    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    rpc.call(
        "approval.decide",
        {"approval_id": card["id"], "decision": "approve", "expected_revision": 1},
    )

    def now() -> Json:
        cards = rpc.call("approval.list", {"include_recent": True})["cards"]
        return next(each for each in cards if each["id"] == card["id"])

    until(lambda: now()["status"] == "pending" and now()["lifecycle"]["failed_before"] is not None)
    assert now()["lifecycle"]["failed_before"]["connection_id"] == result["connection_id"]
    [asked] = rpc.call("connect_card.list", {"session_id": session_id})["cards"]
    assert (asked["connector"], asked["state"]) == ("slack", "waiting")
    assert fake_slack.content(WORKSPACE).posts == []


def test_long_twins_seed_creates_separate_unsent_invites_without_a_fixture_restart(
    rpc: Rpc,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(sys, "path", [str(SKILL), *sys.path])
    seed = SKILL / "seed-lost-slack.py"
    monkeypatch.setattr(sys, "argv", [str(seed), "--long-twins"])
    runpy.run_path(str(seed), run_name="__main__")
    result = json.loads(capsys.readouterr().out)
    cards = [
        card for card in rpc.call("approval.list")["cards"] if card["id"] in result["approval_ids"]
    ]
    assert {card["status"] for card in cards} == {"pending"}
    assert len({card["session_id"] for card in cards}) == 2
    titles = {card["row_title"] for card in cards}
    assert len(titles) == 1
    [truncated] = titles
    assert truncated.endswith("…")
    details = [card["row_detail"] for card in cards]
    assert all(detail is not None for detail in details)
    assert len(set(details)) == 2
    runpy.run_path(str(seed), run_name="__main__")
    assert json.loads(capsys.readouterr().out) == result

    first, second = cards
    rpc.call(
        "approval.decide",
        {
            "approval_id": first["id"],
            "decision": "dismiss",
            "expected_revision": first["content_revision"],
        },
    )
    remaining = [card for card in rpc.call("approval.list")["cards"] if card["id"] == second["id"]]
    assert len(remaining) == 1
    assert remaining[0]["row_detail"] is None


def test_rolodex_scenes_matches_delete_from_people_card_wake(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from atlas.harness.card_wakes import after_decision
    from atlas.store.approvals import Card

    monkeypatch.setattr(sys, "path", [str(SKILL), *sys.path])
    scenes = runpy.run_path(str(SKILL / "rolodex_scenes.py"))["SCENES"]
    card = Card(
        id="card-1",
        session_id="sess-1",
        tool_call_id="tc-1",
        connection_id="rolodex",
        account="People",
        kind="tool.action",
        payload={},
        proposed_payload=None,
        summary="Delete from People: Leo Grant, Brightwater",
        status="sent",
        problem=None,
        result_id=None,
        result_link=None,
        outcome={"deleted": ["Leo Grant", "Brightwater"]},
        created_at=1.0,
        decided_at=2.0,
    )
    wake = after_decision(card, allowed="Allow", provider="People").lower()
    assert any(key in wake for key in scenes)
