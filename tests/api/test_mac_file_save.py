"""Atlas saves a file to the rep's Mac when the rep asks: CopyFromCloudComputer sends a file from
the cloud computer to the Mac its machineId names a chunk at a time, into Downloads unless the
rep says where, and says where it went
(.scratch/mac-files/issues/05-atlas-saves-files-to-the-mac.md)."""

import base64
import json
from typing import Any

from fastapi.testclient import TestClient

from atlas.tools.toolsets import tools_in
from tests.api.cloud_computers import name_cloud_computer
from tests.api.fake_mac import FakeMac, mac_on_the_line, start_run, tool_output
from tests.api.rpc import Rpc
from tests.api.test_ws_approvals import card_of, decide, updates_until_settled
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI

type Json = dict[str, Any]


def take_chunks(mac: FakeMac, *, saved_as: str, trashed: list[str] | None = None) -> list[Json]:
    """Answer every files.write ask until the one that ends the file; returns what was asked."""
    asks: list[Json] = []
    while True:
        ask = mac.next_ask()
        asks.append(ask)
        end = ask["params"]["end"]
        mac.answer(ask, {"path": saved_as, "trashed": (trashed or []) if end else []})
        if end:
            return asks


def sent(asks: list[Json]) -> bytes:
    return b"".join(base64.b64decode(ask["params"]["data"]) for ask in asks)


def test_a_file_is_copied_into_downloads_unless_the_rep_says_where(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    words = "Acme call notes\n\nPilot in November."
    fake_cloud_computer.file("~/notes/Acme call.md", words.encode())
    arguments = {"cloud_path": "~/notes/Acme call.md", "machineId": "mac-1"}
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, "CopyFromCloudComputer", arguments)
        asks = take_chunks(mac, saved_as="~/Downloads/Acme call.md")
        events = rpc.events_until_complete()

    (ask,) = asks
    assert ask["method"] == "files.write"
    assert {k: ask["params"][k] for k in ("path", "offset", "end", "replace")} == {
        "path": "~/Downloads/Acme call.md",
        "offset": 0,
        "end": True,
        "replace": False,
    }
    assert sent(asks).decode() == words
    saved = tool_output(fake_openai)
    assert saved["machineId"] == "mac-1"
    assert saved["path"] == "~/Downloads/Acme call.md"
    assert saved["message"] == "Saved ~/Downloads/Acme call.md on Rowan's MacBook Pro."
    assert events[-1]["payload"]["status"] == "complete"
    assert not any(event["type"] == "approval.request" for event in events)


def test_a_cloud_computer_file_goes_to_the_mac_in_chunks_of_one_upload(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    proposal = bytes(range(256)) * 9_000
    fake_cloud_computer.file("work/Acme proposal.pdf", proposal)
    arguments = {
        "cloud_path": "work/Acme proposal.pdf",
        "computer_path": "~/Work/Clients/Acme/",
        "machineId": "mac-1",
    }
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, "CopyFromCloudComputer", arguments)
        asks = take_chunks(mac, saved_as="~/Work/Clients/Acme/Acme proposal.pdf")
        events = rpc.events_until_complete()

    assert len(asks) == 3
    assert [ask["params"]["offset"] for ask in asks] == [0, 1024 * 1024, 2 * 1024 * 1024]
    assert {ask["params"]["upload"] for ask in asks} == {asks[0]["params"]["upload"]}
    assert {ask["params"]["path"] for ask in asks} == {"~/Work/Clients/Acme/Acme proposal.pdf"}
    assert sent(asks) == proposal
    assert tool_output(fake_openai)["status"] == "sent"
    assert not any(event["type"] == "approval.request" for event in events)


def test_replacing_says_what_went_to_the_trash(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("~/notes.md", b"new")
    arguments = {
        "cloud_path": "~/notes.md",
        "computer_path": "~/Work/notes.md",
        "replace": True,
        "machineId": "mac-1",
    }
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, "CopyFromCloudComputer", arguments)
        card = card_of(rpc.events_until_complete())
        decide(rpc, card, "approve")
        asks = take_chunks(mac, saved_as="~/Work/notes.md", trashed=["~/Work/notes.md"])
        done = updates_until_settled(rpc)[-1]

    assert asks[0]["params"]["replace"] is True
    assert "went to the Trash" in json.loads(done["action_result"])["message"]


def test_copying_needs_the_file_on_the_cloud_computer(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_files"):
        start_run(fake_openai, rpc, "CopyFromCloudComputer", {"machineId": "mac-1"})
        rpc.events_until_complete()

    assert "cloud_path" in tool_output(fake_openai)["error"]


def test_a_call_by_the_old_name_and_its_device_id_still_saves_words(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    # A stored session or skill may still name mac_file_save, with its words and its device_id.
    arguments = {"name": "Acme call.md", "text": "Pilot in November.", "device_id": "mac-1"}
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, "mac_file_save", arguments)
        asks = take_chunks(mac, saved_as="~/Downloads/Acme call.md")
        rpc.events_until_complete()

    assert asks[0]["params"]["path"] == "~/Downloads/Acme call.md"
    assert sent(asks) == b"Pilot in November."
    assert tool_output(fake_openai)["machineId"] == "mac-1"


def test_compose_never_saves_to_the_mac() -> None:
    assert "CopyFromCloudComputer" in tools_in("chat")
    assert "CopyFromCloudComputer" not in tools_in("compose")
