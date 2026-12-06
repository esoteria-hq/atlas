"""Chat finds files anywhere on the user's Mac: SearchComputerFiles and ListComputerFolder ask
the Mac on
the device line at the moment they run, and say plainly when no Mac can answer
(.scratch/mac-files/issues/01-chat-finds-files-anywhere-on-the-mac.md)."""

import json
from typing import Any, get_args

from fastapi.testclient import TestClient

from atlas import files_computer
from atlas.api.contracts.mac_files import MacFileKind
from atlas.devices.devices import ENGINE_DEVICE_ID
from atlas.tools.on_the_mac import LOOK_AGAIN_S, NOT_GRANTED, PERMISSION_WAIT_S
from atlas.tools.registry import definitions
from tests.api.conftest import Waits
from tests.api.fake_mac import mac_on_the_line, start_run, tool_output
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI

type Json = dict[str, Any]

# 2026-10-08 12:00 UTC.
WEDNESDAY_NOON = 1_791_460_800.0

PRICING_DECK = {
    "path": "~/Work/Clients/Acme/Acme pricing.key",
    "size": 4_200_000,
    "changed": WEDNESDAY_NOON,
    "kind": "presentation",
    "only_in_icloud": False,
}


def test_mac_files_search_asks_the_mac_and_names_the_mac_each_file_is_on(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, "SearchComputerFiles", {"words": "Acme pricing"})
        ask = mac.next_ask()
        mac.answer(ask, {"files": [PRICING_DECK], "more": False, "walked": False})
        events = rpc.events_until_complete()

    assert ask["method"] == "files.search"
    assert ask["params"] == {
        "words": "Acme pricing",
        "name": None,
        "kind": None,
        "folder": None,
        "changed_after": None,
        "changed_before": None,
        "limit": 20,
    }
    found = tool_output(fake_openai)
    assert found["computer"] == "Rowan's MacBook Pro"
    assert found["machineId"] == "mac-1"
    assert found["files"] == [
        {**PRICING_DECK, "changed": "2026-10-08T12:00:00+00:00"},
    ]
    assert events[-1]["payload"]["status"] == "complete"


def test_a_search_narrowed_by_folder_kind_and_time_sends_them_to_the_mac(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    arguments = {
        "name": "pricing",
        "kind": "presentation",
        "folder": "~/Work",
        "after": "2026-10-01",
        "before": "2026-10-09",
        "max_results": 80,
    }
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, "SearchComputerFiles", arguments)
        ask = mac.next_ask()
        mac.answer(ask, {"files": [], "more": False, "walked": False})
        rpc.events_until_complete()

    assert ask["params"] == {
        "words": None,
        "name": "pricing",
        "kind": "presentation",
        "folder": "~/Work",
        "changed_after": 1_790_812_800.0,
        "changed_before": 1_791_504_000.0,
        "limit": 50,
    }
    assert "No files" in tool_output(fake_openai)["message"]


def test_a_search_with_more_matches_says_how_to_narrow_and_a_walk_says_it_read_names_only(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(
            fake_openai, rpc, "SearchComputerFiles", {"name": "deck", "folder": "/Volumes/T7"}
        )
        ask = mac.next_ask()
        mac.answer(ask, {"files": [PRICING_DECK], "more": True, "walked": True})
        rpc.events_until_complete()

    message = tool_output(fake_openai)["message"]
    assert "More files matched" in message
    assert "by name only" in message


def test_a_search_the_engines_own_device_answers_names_the_computer_never_spotlight(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    files_computer.engine_reads_on("linux")
    with mac_on_the_line(
        client, "mac_files", device_id=ENGINE_DEVICE_ID, name="framework", platform="linux"
    ) as engine:
        start_run(fake_openai, rpc, "SearchComputerFiles", {"words": "Acme"})
        ask = engine.next_ask()
        engine.answer(ask, {"files": [PRICING_DECK], "more": False, "walked": True})
        rpc.events_until_complete()

    found = tool_output(fake_openai)
    assert (found["computer"], found["machineId"]) == ("framework", ENGINE_DEVICE_ID)
    assert "mac" not in found
    assert "Spotlight" not in found["message"]
    assert "Some files weren't looked inside" in found["message"]
    assert "icloud" not in json.dumps(found).lower(), "that computer has no iCloud to be in"


def test_a_search_with_nothing_to_look_for_is_refused_before_asking_the_mac(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_files"):
        start_run(fake_openai, rpc, "SearchComputerFiles", {"kind": "pdf"})
        rpc.events_until_complete()

    assert "Give words" in tool_output(fake_openai)["error"]


def test_with_files_switched_on_for_no_mac_atlas_says_where_to_switch_it_on(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    start_run(fake_openai, rpc, "SearchComputerFiles", {"words": "Acme"})
    rpc.events_until_complete()

    error = tool_output(fake_openai)["error"]
    assert "Files isn't switched on for any of the user's computers" in error


def test_a_folder_macos_keeps_atlas_out_of_waits_for_the_user_to_allow_it(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, waits: Waits
) -> None:
    refusal = (
        "Atlas cannot read this folder on this Mac. Allow Atlas into it in System Settings,"
        " Privacy & Security, Files and Folders."
    )
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, "SearchComputerFiles", {"words": "Acme", "folder": "~/Desktop"})
        for _ in range(PERMISSION_WAIT_S // LOOK_AGAIN_S):
            mac.refuse(mac.next_ask(), "no_permission", refusal)
        rpc.events_until_complete()

    found = tool_output(fake_openai)
    assert found["error"] == NOT_GRANTED.format("access to its folders")
    assert found["code"] == "no_permission"


def test_mac_folder_list_gives_a_folders_entries_and_how_many_more(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    entries = [
        {"name": "Acme", "folder": True, "size": 0, "changed": WEDNESDAY_NOON},
        {"name": "Northwind.pdf", "folder": False, "size": 81_000, "changed": WEDNESDAY_NOON},
    ]
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, "ListComputerFolder", {"path": "~/Work/Clients"})
        ask = mac.next_ask()
        mac.answer(ask, {"path": "~/Work/Clients", "entries": entries, "more": 12})
        rpc.events_until_complete()

    assert ask["method"] == "files.list"
    assert ask["params"] == {"path": "~/Work/Clients", "hidden": False, "limit": 100}
    listed = tool_output(fake_openai)
    assert listed["path"] == "~/Work/Clients"
    assert [entry["name"] for entry in listed["entries"]] == ["Acme", "Northwind.pdf"]
    assert listed["entries"][1]["changed"] == "2026-10-08T12:00:00+00:00"
    assert "12 more" in listed["message"]


def test_a_later_call_naming_a_device_asks_that_mac_alone(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with (
        mac_on_the_line(client, "mac_files", device_id="mac-1") as first,
        mac_on_the_line(client, "mac_files", device_id="mac-2", name="Studio iMac") as second,
    ):
        second.active()
        first.active()
        start_run(fake_openai, rpc, "ListComputerFolder", {"path": "~", "machineId": "mac-2"})
        ask = second.next_ask()
        second.answer(ask, {"path": "~", "entries": [], "more": 0})
        rpc.events_until_complete()

    assert tool_output(fake_openai)["computer"] == "Studio iMac"


def test_the_kinds_a_search_takes_are_the_ones_the_mac_names() -> None:
    search = next(d for d in definitions("chat") if d["name"] == "SearchComputerFiles")
    assert search["parameters"]["properties"]["kind"]["enum"] == list(
        get_args(MacFileKind.__value__)
    )
