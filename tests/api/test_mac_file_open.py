"""Atlas opens a file on the user's Mac in its own app, or shows it in Finder, when the user
asks: OpenMacFile asks that Mac over the device line, in chat only."""

import pytest
from fastapi.testclient import TestClient

from atlas.tools.toolsets import tools_in
from tests.api.fake_mac import mac_on_the_line, start_run, tool_output
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, prompt_sent


def test_mac_file_open_opens_the_file_in_its_app_on_the_mac(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, "OpenComputerFile", {"path": "~/Work/Acme deck.pptx"})
        ask = mac.next_ask()
        mac.answer(ask, {"path": "~/Work/Acme deck.pptx"})
        events = rpc.events_until_complete()

    assert (ask["method"], ask["params"]) == (
        "files.open",
        {"path": "~/Work/Acme deck.pptx", "how": "app"},
    )
    opened = tool_output(fake_openai)
    assert opened["message"] == "Opened ~/Work/Acme deck.pptx on Rowan's MacBook Pro."
    assert events[-1]["payload"]["status"] == "complete"


def test_mac_file_open_can_show_the_file_in_finder_instead(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(
            fake_openai, rpc, "OpenComputerFile", {"path": "~/Work/Acme deck.pptx", "in": "finder"}
        )
        ask = mac.next_ask()
        mac.answer(ask, {"path": "~/Work/Acme deck.pptx"})
        rpc.events_until_complete()

    assert ask["params"]["how"] == "finder"
    assert "Showed ~/Work/Acme deck.pptx in Finder" in tool_output(fake_openai)["message"]


def test_a_file_the_mac_took_the_open_of_without_answering_may_or_may_not_have_opened(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, "OpenComputerFile", {"path": "~/Work/Acme deck.pptx"})
        assert mac.next_ask()["method"] == "files.open"
    rpc.events_until_complete()

    said = tool_output(fake_openai)
    assert said["uncertain"] is True
    assert "may or may not have happened" in said["error"]


def test_compose_reads_the_macs_files_but_never_opens_or_changes_them() -> None:
    compose = tools_in("compose")

    assert {"SearchComputerFiles", "ListComputerFolder", "Read"} <= set(compose)
    assert "OpenComputerFile" not in compose
    assert "OpenComputerFile" in tools_in("chat")


def test_the_chat_is_told_to_attach_a_mac_file_by_its_path_for_its_card(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    start_run(fake_openai, rpc, "SearchComputerFiles", {"words": "Acme"})
    rpc.events_until_complete()

    [send] = [tool for tool in fake_openai.requests[0]["tools"] if tool["name"] == "SendToUser"]
    assert "a file on the user's computer by the path a tool there returned" in send["description"]
    assert "goes exactly as given, ~/… included" in send["description"]
    assert "MEDIA" not in prompt_sent(fake_openai.requests[0])


@pytest.mark.usefixtures("streaming_chat")
def test_opening_asks_the_mac_used_last_alone_never_the_next_when_it_goes_quiet(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_files", device_id="mac-2", name="Studio iMac") as second:
        second.active()
        with mac_on_the_line(client, "mac_files", device_id="mac-1") as first:
            first.active()
            start_run(fake_openai, rpc, "OpenComputerFile", {"path": "~/Work/deck.pptx"})
            first.next_ask()
        events = rpc.events_until_complete()
        assert second.asks_nothing_for(0.5)

    step = next(e for e in events if e["type"] == "tool.complete")["payload"]
    assert step["ok"] is False
    assert "Rowan's MacBook Pro" in step["summary"]


def test_open_computer_file_routes_to_connected_linux_desktop_app_without_mac_files(
    tmp_path: object,
    monkeypatch: object,
    app_options: dict[str, object],
    fake_openai: FakeOpenAI,
    request: object,
) -> None:
    from pathlib import Path
    from typing import Any

    from atlas import config_profile, paths
    from tests.api.rpc import RpcError
    from tests.waits import until

    mp: Any = monkeypatch
    req: Any = request
    home = Path(str(tmp_path)) / "home"
    (home / "Documents").mkdir(parents=True)
    (home / "Documents" / "probe.txt").write_text("ready")
    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text(f"files:\n  home: {home}\n")
    mp.setattr(config_profile, "self_hosted", lambda: True)
    mp.setattr("sys.platform", "linux")
    app_options["own_work"] = {"engine_files"}
    client: TestClient = req.getfixturevalue("client")
    rpc: Rpc = req.getfixturevalue("rpc")

    def ready() -> bool:
        try:
            rpc.call("mac_file.read", {"path": "~/Documents/probe.txt"})
            return True
        except RpcError:
            return False

    until(ready)

    # With a connected Linux desktop app (advertising no mac_files), OpenComputerFile routes there.
    with mac_on_the_line(
        client, device_id="linux-desktop-1", name="Framework", platform="linux"
    ) as desktop:
        start_run(
            fake_openai,
            rpc,
            "OpenComputerFile",
            {"path": "~/Documents/deck.pptx", "in": "finder", "machineId": "engine"},
        )
        ask = desktop.next_ask()
        desktop.answer(ask, {"path": "~/Documents/deck.pptx"})
        rpc.events_until_complete()

    assert (ask["method"], ask["params"]) == (
        "files.open",
        {"path": "~/Documents/deck.pptx", "how": "finder"},
    )
    opened = tool_output(fake_openai)
    assert opened["machineId"] == "linux-desktop-1"
    assert "file manager" in opened["message"]


@pytest.mark.anyio
async def test_open_computer_file_refuses_when_no_desktop_app_is_connected(
    tmp_path: object,
) -> None:
    import json
    from contextlib import closing
    from pathlib import Path

    from atlas.api.engine_device import EngineDevice
    from atlas.devices.devices import Devices
    from atlas.memory.store import MemoryStore
    from atlas.store.db import connect
    from atlas.tools.mac_file_changes import mac_file_open
    from atlas.tools.tool_context import RunContext, ServiceContext, ToolContext

    home = Path(str(tmp_path)) / "home"
    (home / "Documents").mkdir(parents=True)
    with closing(connect()) as database:
        devices = Devices(database)
        EngineDevice(devices, platform="linux", home=home, name="framework").tick(0.0)
        context = ToolContext(
            "s-open",
            MemoryStore(),
            database,
            services=ServiceContext(devices=devices),
            run_state=RunContext(trigger="chat"),
        )
        raw = await mac_file_open({"path": "~/Documents/deck.pptx", "machineId": "engine"}, context)
    assert "desktop app" in json.loads(raw)["error"]


def test_old_open_mac_file_name_still_resolves(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, "OpenMacFile", {"path": "~/Work/Acme deck.pptx"})
        ask = mac.next_ask()
        mac.answer(ask, {"path": "~/Work/Acme deck.pptx"})
        rpc.events_until_complete()

    assert ask["method"] == "files.open"
    assert "Opened ~/Work/Acme deck.pptx" in tool_output(fake_openai)["message"]
