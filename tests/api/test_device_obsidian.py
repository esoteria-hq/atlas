"""On-demand Obsidian tools ask the selected device and bind writes to a read's vault and note."""

from fastapi.testclient import TestClient

from atlas import config
from tests.api.fake_mac import FakeMac, mac_on_the_line, start_run, tool_output
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI


def test_obsidian_reads_on_demand_over_the_device_line(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "obsidian") as device:
        start_run(fake_openai, rpc, "SearchObsidian", {"query": "Pilot"})
        ask = device.next_ask()
        assert ask["method"] == "obsidian.search"
        device.answer(
            ask,
            {
                "vault_id": "vault-one",
                "vault": "Sales",
                "notes": [
                    {"path": "Pilot.md", "modified": "2026-10-11T10:00:00Z", "snippet": "Pilot"}
                ],
                "more": False,
                "next_cursor": None,
            },
        )
        rpc.events_until_complete()
    assert tool_output(fake_openai)["machineId"] == "mac-1"
    assert tool_output(fake_openai)["notes"][0]["path"] == "Pilot.md"


def test_obsidian_edit_is_pinned_to_the_device_and_read_fingerprint(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "obsidian") as device:
        start_run(
            fake_openai,
            rpc,
            "EditObsidianNote",
            {
                "device_id": "mac-1",
                "vault_id": "vault-one",
                "path": "Pilot.md",
                "fingerprint": "read-version",
                "old_text": "November",
                "new_text": "December",
            },
        )
        ask = device.next_ask()
        assert ask["method"] == "obsidian.write"
        assert ask["params"] == {
            "path": "Pilot.md",
            "vault_id": "vault-one",
            "operation": "edit",
            "text": "December",
            "old_text": "November",
            "fingerprint": "read-version",
        }
        device.answer(
            ask, {"vault_id": "vault-one", "path": "Pilot.md", "fingerprint": "new-version"}
        )
        events = rpc.events_until_complete()
    assert tool_output(fake_openai)["fingerprint"] == "new-version"
    assert tool_output(fake_openai)["machineId"] == "mac-1"
    assert not any(event["type"] == "approval.request" for event in events)
    assert rpc.call("approval.list")["cards"] == []


def test_obsidian_write_needs_a_device_vault_and_fingerprint(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "obsidian"):
        start_run(fake_openai, rpc, "AppendObsidianNote", {"path": "Pilot.md", "text": "Friday"})
        rpc.events_until_complete()
    assert "Read or search" in tool_output(fake_openai)["error"]


def test_a_windows_device_can_read_its_selected_vault(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with client.websocket_connect("/device") as socket:
        socket.send_json(
            {
                "type": "hello",
                "device_id": "windows-one",
                "name": "Sales laptop",
                "platform": "windows",
                "connectors": ["obsidian"],
            }
        )
        assert socket.receive_json() == {"type": "ready"}
        device = FakeMac(socket)
        start_run(
            fake_openai,
            rpc,
            "ReadObsidianNote",
            {"path": "Pilot.md", "device_id": "windows-one", "vault_id": "sales"},
        )
        ask = device.next_ask()
        assert ask["params"] == {"path": "Pilot.md", "vault_id": "sales"}
        device.answer(
            ask,
            {
                "vault_id": "sales",
                "vault": "Sales",
                "path": "Pilot.md",
                "text": "# Pilot",
                "fingerprint": "read-version",
            },
        )
        rpc.events_until_complete()
    assert tool_output(fake_openai)["machineId"] == "windows-one"
    assert tool_output(fake_openai)["text"] == "# Pilot"


def test_obsidian_search_with_after_sends_modified_after_in_utc(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    with mac_on_the_line(client, "obsidian") as device:
        start_run(fake_openai, rpc, "SearchObsidian", {"after": "2026-10-11T15:30"})
        ask = device.next_ask()
        assert ask["method"] == "obsidian.search"
        assert ask["params"]["query"] == ""
        assert ask["params"]["modified_after"] == "2026-10-11T10:00:00+00:00"
        device.answer(
            ask,
            {
                "vault_id": "vault-one",
                "vault": "Sales",
                "notes": [
                    {
                        "path": "Projects/Launch.md",
                        "modified": "2026-10-11T10:30:00Z",
                        "snippet": "Launch notes",
                    }
                ],
                "more": False,
                "next_cursor": None,
            },
        )
        rpc.events_until_complete()
    assert tool_output(fake_openai)["notes"][0]["path"] == "Projects/Launch.md"
