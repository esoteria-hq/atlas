"""A routine's task folder in the cloud computer's home folder: `routines/<name>`, named when the
routine is created, sent by every run, kept through a rename, and each run's published result
a new version of which `SearchPublishedFiles` lists the newest."""

import base64
import hashlib
from contextlib import closing

from atlas.store.db import connect, transaction
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Json, Rpc
from tests.api.test_routine_cards import wait_for_card
from tests.api.tool_runs import run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

NIGHTLY = {
    "name": "Nightly leads",
    "instruction": "Refresh the leads document",
    "trigger": {"kind": "schedule", "cron": "0 2 * * *", "timezone": "UTC"},
}


def _run(fake_openai: FakeOpenAI, rpc: Rpc, routine: Json, *calls: ToolCall) -> Json:
    for call in calls:
        fake_openai.reply(call)
    fake_openai.reply("Done.")
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    return wait_for_card(rpc, task_id, "completed")


def _write_folders(fake_cloud_computer: FakeCloudComputer) -> list[str | None]:
    return [
        request.body.get("folder")
        for request in fake_cloud_computer.requests
        if request.path == "/files/write"
    ]


def test_every_run_of_a_routine_sends_its_folder_and_a_rename_keeps_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    routine = rpc.call("routine.save", NIGHTLY)["routine"]
    write = ToolCall("WriteFile", {"path": "leads.md", "content": "Acme"})
    _run(fake_openai, rpc, routine, write)
    renamed = rpc.call("routine.save", {**NIGHTLY, "id": routine["id"], "name": "Leads"})
    _run(fake_openai, rpc, renamed["routine"], write)

    assert _write_folders(fake_cloud_computer) == ["routines/Nightly leads"] * 2


def test_two_routines_with_the_same_name_get_different_folders(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    first = rpc.call("routine.save", NIGHTLY)["routine"]
    second = rpc.call("routine.save", NIGHTLY)["routine"]
    write = ToolCall("WriteFile", {"path": "leads.md", "content": "Acme"})
    _run(fake_openai, rpc, first, write)
    _run(fake_openai, rpc, second, write)

    assert _write_folders(fake_cloud_computer) == [
        "routines/Nightly leads",
        "routines/Nightly leads (1)",
    ]


def test_a_routine_saved_before_folders_gets_one_on_its_next_run(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    routine = rpc.call("routine.save", NIGHTLY)["routine"]
    with closing(connect()) as database, transaction(database):
        database.execute("DELETE FROM routine_folders WHERE routine_id=?", (routine["id"],))
    _run(fake_openai, rpc, routine, ToolCall("WriteFile", {"path": "a.md", "content": "A"}))

    assert _write_folders(fake_cloud_computer) == ["routines/Nightly leads"]


def test_each_runs_published_result_is_kept_and_made_files_lists_the_newest(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    routine = rpc.call("routine.save", NIGHTLY)["routine"]
    publish = ToolCall("PublishFile", {"path": "leads.md"})
    fake_cloud_computer.file("leads.md", b"Acme")
    monday = _run(fake_openai, rpc, routine, publish)
    fake_cloud_computer.file("leads.md", b"Acme\nGlobex")
    tuesday = _run(fake_openai, rpc, routine, publish)

    kept = [
        base64.b64decode(rpc.call("artifact.read", {"id": card["files"][0]["id"]})["data"])
        for card in (monday, tuesday)
    ]
    assert kept == [b"Acme", b"Acme\nGlobex"]
    found = run_tool(fake_openai, rpc, "SearchPublishedFiles", {"query": "leads"}).result["files"]
    assert [(each["name"], each["made_in"], each["expected_digest"]) for each in found] == [
        ("leads.md", "Nightly leads", hashlib.sha256(b"Acme\nGlobex").hexdigest())
    ]


def test_a_document_overwrite_outside_the_task_folder_changes_that_file(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    routine = rpc.call("routine.save", NIGHTLY)["routine"]
    fake_cloud_computer.file("~/chats/Pricing/notes.txt", b"Price: 100")
    edit = ToolCall(
        "WriteDocument",
        {
            "name": "notes.txt",
            "source": {"path": "~/chats/Pricing/notes.txt"},
            "replacements": {"100": "120"},
            "overwrite": True,
        },
    )
    _run(fake_openai, rpc, routine, edit)

    [write] = [r.body for r in fake_cloud_computer.requests if r.path == "/files/write"]
    assert (write["path"], write["folder"], write["content"]) == (
        "~/chats/Pricing/notes.txt",
        "routines/Nightly leads",
        "Price: 120",
    )
    assert fake_cloud_computer.content("~/chats/Pricing/notes.txt") == b"Price: 120"
