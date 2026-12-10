"""End-to-end tests for Playbooks across RPC, ManagePlaybook tool, tool_effects, and CLI."""

import json
import uuid

import pytest

from atlas.cli import main
from atlas.tools.acts import acts
from atlas.tools.tool_effects import only_reads, parallel_safe, scope_checked
from tests.api.rpc import Rpc, RpcError
from tests.api.tool_runs import run_tool
from tests.fakes.fake_openai import FakeOpenAI

STARTERS = {
    "playbook-watchlist",
    "playbook-weekly-planner",
    "playbook-account-signals",
}


def test_starter_playbooks_are_listed_and_inspectable_via_rpc(rpc: Rpc) -> None:
    listed = rpc.call("playbook.list")["playbooks"]
    by_name = {entry["name"]: entry for entry in listed}

    assert set(by_name) >= STARTERS
    watchlist = by_name["playbook-watchlist"]
    assert watchlist["adopted"] is False
    assert watchlist["playbook"]["default_schedule"] == "0 9 * * 1-5"
    assert watchlist["playbook"]["needs"] == ["web"]
    assert watchlist["playbook"]["starts_enabled"] is False
    assert set(watchlist["include_tools"]) == {"UpdateOpenItems", "SearchRolodex"}

    inspected = rpc.call("playbook.inspect", {"playbook_id": "playbook-weekly-planner"})
    assert inspected["playbook"]["name"] == "playbook-weekly-planner"
    assert inspected["playbook"]["playbook"]["default_schedule"] == "0 8 * * 1"
    assert inspected["playbook"]["playbook"]["getting_started"]
    assert "Weekly Planner Playbook" in inspected["instructions"]


def test_rpc_adopt_starts_paused_and_configure_enforces_guardrails(rpc: Rpc) -> None:
    adopted = rpc.call(
        "playbook.adopt",
        {
            "request_key": uuid.uuid4().hex,
            "playbook_id": "playbook-watchlist",
            "preferences": {"targets": ["Acme"], "cadence": "weekdays"},
            "state": {"cursor": "2026-12-10"},
        },
    )

    assert adopted["enabled"] is False
    assert adopted["schedule"] == "0 9 * * 1-5"
    assert adopted["preferences"] == {"targets": ["Acme"], "cadence": "weekdays"}
    assert adopted["state"] == {"cursor": "2026-12-10"}
    assert adopted["getting_started"]

    routine_id = adopted["routine_id"]
    configured = rpc.call(
        "playbook.configure",
        {
            "request_key": uuid.uuid4().hex,
            "routine_id": routine_id,
            "preferences": {"alert_threshold": "major"},
            "state": {"cursor": "2026-12-11"},
        },
    )
    assert configured["preferences"] == {
        "targets": ["Acme"],
        "cadence": "weekdays",
        "alert_threshold": "major",
    }
    assert configured["state"] == {"cursor": "2026-12-11"}

    with pytest.raises(RpcError, match="Never|guardrail"):
        rpc.call(
            "playbook.configure",
            {
                "request_key": uuid.uuid4().hex,
                "routine_id": routine_id,
                "preferences": {"disable_guardrails": True},
            },
        )

    status = rpc.call("playbook.status")
    assert status["max_runs_per_hour"] >= 1
    matching = [row for row in status["adoptions"] if row["routine_id"] == routine_id]
    assert len(matching) == 1
    assert matching[0]["enabled"] is False
    assert matching[0]["live_version"] == adopted["version"]


def test_rpc_adopt_supports_explicit_activate_and_rejects_fast_schedules(rpc: Rpc) -> None:
    with pytest.raises(RpcError, match="5 minutes"):
        rpc.call(
            "playbook.adopt",
            {
                "request_key": uuid.uuid4().hex,
                "playbook_id": "playbook-account-signals",
                "schedule": "@every 2m",
            },
        )

    activated = rpc.call(
        "playbook.adopt",
        {
            "request_key": uuid.uuid4().hex,
            "playbook_id": "playbook-account-signals",
            "activate": True,
        },
    )
    assert activated["enabled"] is True


def test_manage_playbook_tool_end_to_end_and_shared_effects(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    for read_action in ("list", "inspect", "status"):
        args = {"action": read_action}
        assert only_reads("ManagePlaybook", args)
        assert parallel_safe("ManagePlaybook", args)
        assert not scope_checked("ManagePlaybook", args)
        assert not acts("ManagePlaybook", args)

    for write_action in ("adopt", "configure"):
        args = {"action": write_action}
        assert not only_reads("ManagePlaybook", args)
        assert not parallel_safe("ManagePlaybook", args)
        assert scope_checked("ManagePlaybook", args)
        assert acts("ManagePlaybook", args)

    listed = run_tool(fake_openai, rpc, "ManagePlaybook", {"action": "list"})
    assert {p["name"] for p in listed.result["playbooks"]} >= STARTERS

    inspected = run_tool(
        fake_openai,
        rpc,
        "ManagePlaybook",
        {"action": "inspect", "playbook_id": "playbook-watchlist"},
    )
    assert inspected.result["default_schedule"] == "0 9 * * 1-5"
    assert inspected.result["never"]

    adopted = run_tool(
        fake_openai,
        rpc,
        "ManagePlaybook",
        {
            "action": "adopt",
            "playbook_id": "playbook-watchlist",
            "preferences": {"targets": ["Northwind"]},
        },
    )
    assert adopted.result["enabled"] is False
    routine_id = adopted.result["routine_id"]

    configured = run_tool(
        fake_openai,
        rpc,
        "ManagePlaybook",
        {
            "action": "configure",
            "routine_id": routine_id,
            "state": {"seen": ["https://example.com/1"]},
        },
    )
    assert configured.result["preferences"] == {"targets": ["Northwind"]}
    assert configured.result["state"] == {"seen": ["https://example.com/1"]}

    status = run_tool(fake_openai, rpc, "ManagePlaybook", {"action": "status"})
    assert any(row["routine_id"] == routine_id for row in status.result["adoptions"])


def test_cli_playbooks_list_and_status_plain_and_json(
    rpc: Rpc, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["playbooks", "list", "--json"])
    listed = json.loads(capsys.readouterr().out)
    assert {p["name"] for p in listed["playbooks"]} >= STARTERS

    main(["playbooks", "list"])
    plain_list = capsys.readouterr().out
    assert "playbook-watchlist" in plain_list

    adopted = rpc.call(
        "playbook.adopt",
        {
            "request_key": uuid.uuid4().hex,
            "playbook_id": "playbook-weekly-planner",
            "preferences": {"top_priorities_limit": 3},
        },
    )

    main(["playbooks", "status", "--json"])
    status_json = json.loads(capsys.readouterr().out)
    assert any(row["routine_id"] == adopted["routine_id"] for row in status_json["adoptions"])
    assert status_json["max_runs_per_hour"] >= 1

    main(["playbooks", "status"])
    plain_status = capsys.readouterr().out
    assert "playbook-weekly-planner" in plain_status
    assert "paused" in plain_status
