"""A chat's task folder in the cloud computer's home folder: named the first time the chat uses
the cloud computer, sent with every request it makes there, and never changed by a rename."""

import hashlib

from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


def _write(fake_openai: FakeOpenAI, rpc: Rpc, session: str, ask: str, path: str) -> None:
    fake_openai.reply(ToolCall("WriteFile", {"path": path, "content": "Acme"}))
    fake_openai.reply("Done.")
    rpc.submit(session, ask)


def _folders(fake_cloud_computer: FakeCloudComputer) -> list[str | None]:
    return [
        request.body.get("folder")
        for request in fake_cloud_computer.requests
        if request.path == "/files/write"
    ]


def test_every_request_of_a_chat_names_its_folder_and_a_rename_keeps_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    session = rpc.call("session.create")["session_id"]
    _write(fake_openai, rpc, session, "Build a lead list", "leads.csv")
    rpc.call("session.rename", {"session_id": session, "title": "Q4 pipeline"})
    _write(fake_openai, rpc, session, "Add Globex to it", "leads.csv")

    assert _folders(fake_cloud_computer) == ["chats/Build a lead list"] * 2


def test_two_chats_with_the_same_title_get_different_folders(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    first = rpc.call("session.create")["session_id"]
    second = rpc.call("session.create")["session_id"]
    _write(fake_openai, rpc, first, "Build a lead list", "leads.csv")
    _write(fake_openai, rpc, second, "Build a lead list", "leads.csv")

    assert _folders(fake_cloud_computer) == [
        "chats/Build a lead list",
        "chats/Build a lead list (1)",
    ]


def test_publishing_a_file_in_the_home_folder_names_the_chats_folder(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("~/chats/Monday/leads.csv", b"Acme\n")
    fake_openai.reply(ToolCall("PublishFile", {"path": "~/chats/Monday/leads.csv"}))
    fake_openai.reply("Published.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Publish Monday's lead list")

    asked = [r for r in fake_cloud_computer.requests if r.path in ("/files/info", "/files/read")]
    assert [r.body.get("folder") for r in asked] == ["chats/Publish Monday's lead list"] * 2


def test_a_file_named_by_the_home_folders_machine_path_is_asked_for_by_its_tilde_path(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("~/uploads/leads.csv", b"Acme\n")
    fake_openai.reply(ToolCall("Read", {"path": "/data/home/uploads/leads.csv"}))
    fake_openai.reply("Read.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Read the leads")

    (asked,) = [r for r in fake_cloud_computer.requests if r.path == "/files/lines"]
    assert asked.body["path"] == "~/uploads/leads.csv"


def test_an_old_tasks_full_path_is_asked_for_as_its_work_path(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    # Old transcripts spell a task's own files by the folder it had before the home folder; the
    # cloud computer finds `work/` in that task's old folder, wherever moving in put it.
    name_cloud_computer()
    fake_cloud_computer.file("work/report.csv", b"name\nAcme\n")
    fake_cloud_computer.file("work/notes.txt", b"Acme\n")

    def own(_: object) -> dict[str, str]:
        (first,) = [r for r in fake_cloud_computer.requests if r.path == "/files/lines"]
        digest = hashlib.sha256(first.body["task_id"].encode()).hexdigest()
        return {"path": f"/data/tasks/{digest}/work/report.csv"}

    fake_openai.reply(ToolCall("Read", {"path": "work/notes.txt"}))
    fake_openai.reply(ToolCall("Read", own))
    fake_openai.reply(ToolCall("Read", {"path": "/data/tasks/" + "a" * 64 + "/work/x.csv"}))
    fake_openai.reply("Read.")
    rpc.submit(rpc.call("session.create")["session_id"], "Read the report")

    # Another task's old folder is none of this task's files, so nothing is asked for it.
    asked = [r.body["path"] for r in fake_cloud_computer.requests if r.path == "/files/lines"]
    assert asked == ["work/notes.txt", "work/report.csv"]


def test_a_file_published_from_the_task_folder_records_its_tilde_path(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("leads.csv", b"Acme\n")

    called = run_tool(fake_openai, rpc, "PublishFile", {"path": "leads.csv"})

    assert called.result["file"]["source_path"] == (
        "~/chats/Perform PublishFile with these requested/leads.csv"
    )
