"""Work Atlas starts on its own reads only the folders the user leaves on for Files, as Manage
Files promises ("any file on this Mac when you ask, and on its own the folders you leave on")."""

import base64
import hashlib
import json
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.api.engine_device import EngineDevice
from atlas.devices.devices import ENGINE_DEVICE_ID, Devices
from atlas.memory.store import MemoryStore
from atlas.store import routines
from atlas.store.db import connect
from atlas.tools import mac_files_own
from atlas.tools.tool_context import RunContext, ServiceContext, ToolContext
from tests.api.fake_mac import mac_on_the_line
from tests.api.rpc import Rpc
from tests.api.test_automatic_routines import settled
from tests.api.tool_results import result_item
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

type Json = dict[str, Any]


def _atlas_s_own_routine(rpc: Rpc) -> str:
    routine_id: str = rpc.call(
        "routine.save",
        {
            "name": "Look over the documents",
            "instruction": "Every Monday, look over the user's documents.",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1"},
        },
    )["routine"]["id"]
    with closing(connect()) as database:
        routines.made_by_atlas(database, routine_id, "atlas_initiated", "a-wake-up")
        database.commit()
    return routine_id


def _output(fake_openai: FakeOpenAI) -> Json:
    return json.loads(result_item(fake_openai, "call-1")["output"])


def test_atlas_s_own_run_never_lists_the_home_folder(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    routine_id = _atlas_s_own_routine(rpc)
    fake_openai.reply(ToolCall("ListComputerFolder", {"path": "~"}, call_id="call-1"))
    fake_openai.reply("Done.")
    with mac_on_the_line(client, "mac_files") as mac:
        task_id = rpc.call("routine.run", {"routine_id": routine_id})["task_id"]
        settled(rpc, task_id)
        nothing_asked = mac.asks_nothing_for(0.3)

    assert nothing_asked
    assert "folders the user leaves on" in _output(fake_openai)["error"]


def test_atlas_s_own_run_reads_no_folder_the_user_switched_off(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    routine_id = _atlas_s_own_routine(rpc)
    fake_openai.reply(
        ToolCall("Read", {"path": "~/Downloads/MSA.pdf", "machineId": "mac-1"}, call_id="call-1")
    )
    fake_openai.reply("Done.")
    with mac_on_the_line(client, "mac_files") as mac:
        task_id = rpc.call("routine.run", {"routine_id": routine_id})["task_id"]
        scope = mac.next_ask()
        mac.answer(
            scope,
            {
                "path": "~/Downloads/MSA.pdf",
                "read_path": "~/Downloads/MSA.pdf",
                "eligible": False,
                "present": True,
                "reason": "Downloads is switched off for Atlas.",
            },
        )
        settled(rpc, task_id)
        nothing_asked_later = mac.asks_nothing_for(0.3)

    assert scope["method"] == "files.scope"
    assert scope["params"] == {"path": "~/Downloads/MSA.pdf", "folder": False}
    assert nothing_asked_later
    assert "folders the user leaves on" in _output(fake_openai)["error"]


def test_a_search_in_atlas_s_own_run_names_a_folder_left_on(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    routine_id = _atlas_s_own_routine(rpc)
    fake_openai.reply(ToolCall("SearchComputerFiles", {"words": "pricing"}, call_id="call-1"))
    fake_openai.reply("Done.")
    with mac_on_the_line(client, "mac_files") as mac:
        task_id = rpc.call("routine.run", {"routine_id": routine_id})["task_id"]
        settled(rpc, task_id)
        nothing_asked = mac.asks_nothing_for(0.3)

    assert nothing_asked
    assert "folder" in _output(fake_openai)["error"]


def _in_reach(path: str) -> Json:
    return {"path": f"{path}/", "read_path": f"{path}/", "eligible": True, "present": True}


def _found(path: str, changed: float) -> Json:
    return {"path": path, "size": 120, "changed": changed, "kind": "text", "only_in_icloud": False}


def test_atlas_s_own_run_listing_the_home_folder_lists_the_folders_open_to_it(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    routine_id = _atlas_s_own_routine(rpc)
    fake_openai.reply(ToolCall("ListComputerFolder", {"path": "~"}, call_id="call-1"))
    fake_openai.reply("Done.")
    with mac_on_the_line(client, "mac_files", files_open=["downloads", "desktop"]) as mac:
        task_id = rpc.call("routine.run", {"routine_id": routine_id})["task_id"]
        settled(rpc, task_id)
        nothing_asked = mac.asks_nothing_for(0.3)

    listed = _output(fake_openai)
    assert nothing_asked
    assert "error" not in listed, listed
    assert [entry["name"] for entry in listed["entries"]] == ["Desktop", "Downloads"]


def test_a_search_in_atlas_s_own_run_with_no_folder_searches_the_folders_open_to_it(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    older = _found("~/Desktop/Lumen renewal notes.txt", 1_791_460_800.0)
    newer = _found("~/Documents/Halvorsen order form.md", 1_791_464_400.0)
    routine_id = _atlas_s_own_routine(rpc)
    fake_openai.reply(ToolCall("SearchComputerFiles", {"words": "order form"}, call_id="call-1"))
    fake_openai.reply("Done.")
    asked: list[Json] = []
    with mac_on_the_line(client, "mac_files", files_open=["documents", "desktop"]) as mac:
        task_id = rpc.call("routine.run", {"routine_id": routine_id})["task_id"]
        found = {"~/Desktop": older, "~/Documents": newer}
        for _ in range(4):
            ask = mac.next_ask()
            asked.append(ask)
            if ask["method"] == "files.scope":
                mac.answer(ask, {**_in_reach(ask["params"]["path"]), "reason": None})
            else:
                files = [found[ask["params"]["folder"]]]
                mac.answer(ask, {"files": files, "more": False, "walked": False})
        settled(rpc, task_id)

    where = [ask["params"].get("path") or ask["params"].get("folder") for ask in asked]
    assert sorted(zip([ask["method"] for ask in asked], where, strict=True)) == [
        ("files.scope", "~/Desktop"),
        ("files.scope", "~/Documents"),
        ("files.search", "~/Desktop"),
        ("files.search", "~/Documents"),
    ]
    searched = _output(fake_openai)
    assert "error" not in searched, searched
    assert [found["path"] for found in searched["files"]] == [newer["path"], older["path"]]


def test_a_refusal_in_atlas_s_own_run_names_only_the_folders_open_to_it(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    icloud = "~/Library/Mobile Documents/com~apple~CloudDocs"
    routine_id = _atlas_s_own_routine(rpc)
    fake_openai.reply(
        ToolCall("SearchComputerFiles", {"words": "Lumen", "folder": icloud}, call_id="call-1")
    )
    fake_openai.reply("Done.")
    with mac_on_the_line(
        client, "mac_files", files_open=["desktop", "documents", "downloads"]
    ) as mac:
        task_id = rpc.call("routine.run", {"routine_id": routine_id})["task_id"]
        scope = mac.next_ask()
        mac.answer(
            scope,
            {
                "path": icloud,
                "read_path": icloud,
                "eligible": False,
                "present": False,
                "reason": "This path is outside the enabled background file scope.",
            },
        )
        settled(rpc, task_id)

    refused = _output(fake_openai)["error"]
    assert "~/Desktop, ~/Documents and ~/Downloads" in refused
    assert "iCloud" not in refused


@pytest.mark.anyio
async def test_atlas_s_own_run_reads_documents_mounted_outside_the_home_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import tempfile

    with tempfile.TemporaryDirectory(dir="/tmp", prefix="atlas-docs-") as short_dir:
        mounted = Path(short_dir) / "documents"
        (mounted / "Acme").mkdir(parents=True)
        (mounted / "Acme" / "brief.md").write_text("Acme renews in March")
        monkeypatch.setenv("ATLAS_DOCUMENTS", str(mounted))
        with closing(connect()) as database:
            devices = Devices(database)
            EngineDevice(devices, platform="linux", home=tmp_path / "home", name="nas").tick(0.0)
            context = ToolContext(
                "s-1",
                MemoryStore(),
                database,
                services=ServiceContext(devices=devices),
                run_state=RunContext(trigger="event"),
            )

            in_reach = await mac_files_own.out_of_own_reach(
                context, f"{mounted}/Acme/brief.md", folder=False, device_id=None
            )
            searched = await mac_files_own.search_in(context, None, None)
            elsewhere = await mac_files_own.out_of_own_reach(
                context, "/etc/hosts", folder=False, device_id=None
            )

        assert not context.asked_by_the_user
        assert in_reach is None
        assert searched == mac_files_own.SearchIn([str(mounted)], ENGINE_DEVICE_ID)
        assert elsewhere is not None and f"({mounted})" in json.loads(elsewhere)["error"]


def test_a_read_of_a_folder_open_to_atlas_s_own_run_is_told_to_list_it(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    routine_id = _atlas_s_own_routine(rpc)
    fake_openai.reply(
        ToolCall("Read", {"path": "~/Desktop", "machineId": "mac-1"}, call_id="call-1")
    )
    fake_openai.reply("Done.")
    with mac_on_the_line(client, "mac_files", files_open=["desktop"]) as mac:
        task_id = rpc.call("routine.run", {"routine_id": routine_id})["task_id"]
        settled(rpc, task_id)
        nothing_asked = mac.asks_nothing_for(0.3)

    refused = _output(fake_openai)["error"]
    assert nothing_asked
    assert "ListComputerFolder" in refused
    assert "isn't in the folders" not in refused


def test_what_atlas_s_own_run_saves_from_the_user_s_file_is_heard_in_their_files(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    notes = b"My pricing guardrails: never discount more than 15% without sign-off.\n"
    path = "~/Desktop/pricing-notes.txt"
    routine_id = _atlas_s_own_routine(rpc)
    fake_openai.reply(ToolCall("Read", {"path": path, "machineId": "mac-1"}, call_id="call-1"))
    fake_openai.reply(
        ToolCall(
            "UpdateMemory",
            {
                "action": "write",
                "section": "Facts",
                "fact": "Never discounts more than 15% without sign-off.",
                "words": "never discount more than 15% without sign-off",
            },
        )
    )
    fake_openai.reply("Done.")
    with mac_on_the_line(client, "mac_files") as mac:
        task_id = rpc.call("routine.run", {"routine_id": routine_id})["task_id"]
        scope = mac.next_ask()
        mac.answer(
            scope,
            {"path": path, "read_path": path, "eligible": True, "present": True, "reason": None},
        )
        read = mac.next_ask()
        mac.answer(
            read,
            {
                "path": path,
                "data": base64.b64encode(notes).decode(),
                "size": len(notes),
                "end": True,
                "fingerprint": hashlib.sha256(notes).hexdigest(),
                "changed": 1_791_460_800.0,
            },
        )
        settled(rpc, task_id)

    [heard] = rpc.call("memory.files")["learned"]["heard"]
    assert heard["heard_in"] == "mac_files"
    assert heard["heard_from"] is None


@pytest.mark.anyio
async def test_whole_disk_chat_param_and_refusal_wording_follow_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atlas import files_computer, paths
    from atlas.tools import mac_files

    files_computer.engine_reads_on("linux")
    home = tmp_path / "home"
    (home / "Documents").mkdir(parents=True)
    (home / "work").mkdir(parents=True)
    (home / "work" / "roadmap.md").write_text("Northwind roadmap")
    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text("files:\n  whole_disk: false\n")

    with closing(connect()) as database:
        devices = Devices(database)
        EngineDevice(devices, platform="linux", home=home, name="framework").tick(0.0)
        bg_ctx = ToolContext(
            "s-bg",
            MemoryStore(),
            database,
            services=ServiceContext(devices=devices),
            run_state=RunContext(trigger="event"),
        )
        chat_ctx = ToolContext(
            "s-chat",
            MemoryStore(),
            database,
            services=ServiceContext(devices=devices),
            run_state=RunContext(trigger="chat"),
        )

        # Off a Mac with whole_disk=False: refusal trims the whole-computer clause.
        refused_off = await mac_files_own.out_of_own_reach(
            bg_ctx, "~/work/roadmap.md", folder=False, device_id=None
        )
        assert refused_off is not None
        assert (
            "the rest of the computer only when the user asks"
            not in json.loads(refused_off)["error"]
        )

        # Chat cannot read ~/work/roadmap.md when whole_disk is off.
        read_off = json.loads(await mac_files.read_on_mac({"path": "~/work/roadmap.md"}, chat_ctx))
        assert "error" in read_off

        # Switch whole_disk: true.
        paths.config_file().write_text("files:\n  whole_disk: true\n")

        # Background run still refuses ~/work/roadmap.md, and now keeps the user-asks clause.
        refused_on = await mac_files_own.out_of_own_reach(
            bg_ctx, "~/work/roadmap.md", folder=False, device_id=None
        )
        assert refused_on is not None
        assert (
            "the rest of the computer only when the user asks." in json.loads(refused_on)["error"]
        )

        # User-initiated chat can list ~, search, and read ~/work/roadmap.md.
        listed = json.loads(await mac_files.mac_folder_list({"path": "~"}, chat_ctx))
        assert "error" not in listed, listed
        assert "work" in [e["name"] for e in listed["entries"]]

        searched = json.loads(await mac_files.mac_files_search({"words": "northwind"}, chat_ctx))
        assert [f["path"] for f in searched["files"]] == ["~/work/roadmap.md"]

        read_on = json.loads(await mac_files.read_on_mac({"path": "~/work/roadmap.md"}, chat_ctx))
        assert "Northwind roadmap" in read_on["content"]


def test_files_reach_rpc_reads_and_toggles_config_on_self_hosted_linux(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atlas import config_profile
    from atlas.devices import local_folders

    monkeypatch.setattr(config_profile, "self_hosted", lambda: True)
    monkeypatch.setattr("sys.platform", "linux")

    initial = rpc.call("files_reach.get", {})
    assert initial["available"] is True
    assert initial["whole_disk"] is False
    assert initial["computer"] in {"computer", "PC"}

    enabled = rpc.call("files_reach.set", {"whole_disk": True})
    assert enabled["available"] is True
    assert enabled["whole_disk"] is True
    assert local_folders.whole_disk_enabled() is True

    disabled = rpc.call("files_reach.set", {"whole_disk": False})
    assert disabled["whole_disk"] is False
    assert local_folders.whole_disk_enabled() is False

    monkeypatch.setattr(config_profile, "self_hosted", lambda: False)
    unavailable = rpc.call("files_reach.get", {})
    assert unavailable == {"available": False, "whole_disk": False, "computer": None}
    from tests.api.rpc import RpcError

    with pytest.raises(RpcError) as error:
        rpc.call("files_reach.set", {"whole_disk": True})
    assert error.value.code == -32602
