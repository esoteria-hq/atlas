"""Work Atlas starts on its own reads only the folders the user leaves on for Files, as Manage
Files promises ("any file on this Mac when you ask, and on its own the folders you leave on"):
ListMacFolder, Read and SearchMacFiles in such a run first ask the Mac whether the path is in
that reach, and refuse what isn't, with nothing listed or read; a run the user asked for still
reaches the whole Mac. What such a run saves to memory from the user's own file is heard in their
files, never said by someone else."""

import base64
import hashlib
import json
from contextlib import closing
from typing import Any

from fastapi.testclient import TestClient

from atlas.store import routines
from atlas.store.db import connect
from tests.api.fake_mac import mac_on_the_line
from tests.api.rpc import Rpc
from tests.api.test_automatic_routines import settled
from tests.api.tool_results import result_item
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

type Json = dict[str, Any]


def _atlas_s_own_routine(rpc: Rpc) -> str:
    """A routine Atlas made itself (a Wake-up's follow-up), so its runs are Atlas's own work."""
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
    fake_openai.reply(ToolCall("ListMacFolder", {"path": "~"}, call_id="call-1"))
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
    fake_openai.reply(ToolCall("SearchMacFiles", {"words": "pricing"}, call_id="call-1"))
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
    fake_openai.reply(ToolCall("ListMacFolder", {"path": "~"}, call_id="call-1"))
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
    fake_openai.reply(ToolCall("SearchMacFiles", {"words": "order form"}, call_id="call-1"))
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
        ToolCall("SearchMacFiles", {"words": "Lumen", "folder": icloud}, call_id="call-1")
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
    assert "ListMacFolder" in refused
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
