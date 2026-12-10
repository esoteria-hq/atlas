"""Requested Mac file edits execute directly; deleting or replacing files waits for review."""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.tools.toolsets import tools_in
from tests.api.fake_mac import mac_on_the_line, start_run, tool_output
from tests.api.rpc import Rpc
from tests.api.test_ws_approvals import card_of, decide, updates_until_settled
from tests.fakes.fake_openai import FakeOpenAI

type Json = dict[str, Any]

OLD_DECKS = ["~/Work/pricing 2023.pptx", "~/Work/pricing 2024.pptx"]


def test_deleting_several_files_sends_each_to_the_trash_and_lists_what_moved(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, "EditComputerFiles", {"action": "trash", "paths": OLD_DECKS})
        card = card_of(rpc.events_until_complete())
        decide(rpc, card, "approve")
        asks: list[Json] = []
        for path in OLD_DECKS:
            ask = mac.next_ask()
            asks.append(ask)
            mac.answer(ask, {"path": path, "trashed": [path]})
        done = updates_until_settled(rpc)[-1]

    assert [(ask["method"], ask["params"]) for ask in asks] == [
        (
            "files.change",
            {"action": "trash", "path": path, "to": None, "name": None, "replace": False},
        )
        for path in OLD_DECKS
    ]
    changed = json.loads(done["body"]["action_result"])
    assert changed["done"] == [{"path": path, "trashed": [path]} for path in OLD_DECKS]
    assert "Moved 2 to the Trash" in changed["message"]
    assert "put them back" in changed["message"]


def test_a_move_says_where_each_went_and_names_one_the_mac_refused(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    arguments = {"action": "move", "paths": OLD_DECKS, "to": "~/Work/Archive"}
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, "EditComputerFiles", arguments)
        first = mac.next_ask()
        mac.answer(first, {"path": "~/Work/Archive/pricing 2023.pptx", "trashed": []})
        mac.refuse(mac.next_ask(), "exists", "~/Work/Archive already holds pricing 2024.pptx.")
        events = rpc.events_until_complete()

    assert first["params"]["to"] == "~/Work/Archive"
    changed = tool_output(fake_openai)
    assert changed["machineId"] == "mac-1"
    assert not any(event["type"] == "approval.request" for event in events)
    assert changed["done"] == [{"path": "~/Work/Archive/pricing 2023.pptx", "trashed": []}]
    assert changed["not_done"] == [
        {
            "path": "~/Work/pricing 2024.pptx",
            "code": "exists",
            "error": "~/Work/Archive already holds pricing 2024.pptx.",
        }
    ]
    assert "replace" in changed["message"]


def test_rename_and_make_folder_take_one_path_and_a_name(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    arguments = {"action": "make_folder", "path": "~/Work", "name": "Q4"}
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, "EditComputerFiles", arguments)
        ask = mac.next_ask()
        mac.answer(ask, {"path": "~/Work/Q4", "trashed": []})
        events = rpc.events_until_complete()

    assert ask["params"] == {
        "action": "make_folder",
        "path": "~/Work",
        "to": None,
        "name": "Q4",
        "replace": False,
    }
    assert tool_output(fake_openai)["done"] == [{"path": "~/Work/Q4", "trashed": []}]
    assert not any(event["type"] == "approval.request" for event in events)


def test_a_change_missing_what_it_needs_is_refused_before_asking_the_mac(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_files"):
        start_run(
            fake_openai, rpc, "EditComputerFiles", {"action": "rename", "path": "~/Work/a.md"}
        )
        rpc.events_until_complete()

    assert "name" in tool_output(fake_openai)["error"]


def test_a_mac_that_goes_away_mid_change_leaves_it_uncertain_and_stops_the_run(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, "EditComputerFiles", {"action": "trash", "path": OLD_DECKS[0]})
        card = card_of(rpc.events_until_complete())
        decide(rpc, card, "approve")
        mac.next_ask()
    done = updates_until_settled(rpc)[-1]
    assert done["status"] == "unknown"
    assert "may or may not" in done["lifecycle"]["problem"]
    [task] = rpc.call("task.list", {"session_id": card["session_id"]})["tasks"]
    assert task["wait_reason"] == "reconciliation"


def test_compose_never_changes_the_macs_files() -> None:
    assert "EditComputerFiles" in tools_in("chat")
    assert "EditComputerFiles" not in tools_in("compose")


def test_old_edit_mac_files_name_still_resolves_to_edit_computer_files(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    arguments = {"action": "make_folder", "path": "~/Work", "name": "Q4"}
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, "EditMacFiles", arguments)
        ask = mac.next_ask()
        mac.answer(ask, {"path": "~/Work/Q4", "trashed": []})
        rpc.events_until_complete()

    assert ask["method"] == "files.change"
    assert tool_output(fake_openai)["done"] == [{"path": "~/Work/Q4", "trashed": []}]


def test_edit_computer_files_runs_on_engine_device_on_linux(
    tmp_path: Any,
    monkeypatch: Any,
    app_options: dict[str, Any],
    fake_openai: FakeOpenAI,
    request: pytest.FixtureRequest,
) -> None:
    from atlas import config_profile, paths
    from tests.api.rpc import RpcError
    from tests.waits import until

    home = tmp_path / "home"
    (home / "Documents").mkdir(parents=True)
    (home / "Documents" / "old.md").write_text("stale")
    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text(f"files:\n  home: {home}\n")
    monkeypatch.setattr(config_profile, "self_hosted", lambda: True)
    monkeypatch.setattr("sys.platform", "linux")
    app_options["own_work"] = {"engine_files"}
    rpc: Rpc = request.getfixturevalue("rpc")

    def ready() -> bool:
        try:
            rpc.call("mac_file.read", {"path": "~/Documents/old.md"})
            return True
        except RpcError:
            return False

    until(ready)

    # Trash goes through the shared Action approval card and moves file to FreeDesktop Trash.
    start_run(
        fake_openai,
        rpc,
        "EditComputerFiles",
        {"action": "trash", "path": "~/Documents/old.md", "machineId": "engine"},
    )
    card = card_of(rpc.events_until_complete())
    assert card["kind"] == "tool.action"
    decide(rpc, card, "approve")
    done = updates_until_settled(rpc)[-1]

    result = json.loads(done["body"]["action_result"])
    assert result["machineId"] == "engine"
    assert not (home / "Documents" / "old.md").exists()
    assert (home / ".local/share/Trash/files/old.md").exists()
    assert (home / ".local/share/Trash/info/old.md.trashinfo").exists()
