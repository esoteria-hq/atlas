"""A background command tells the run that started it when it ends, or when it prints the line
the run said to watch for, from that command's saved receipt: no polling, nothing after Stop."""

import json
import time

import pytest

from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation, task_note
from tests.waits import HANG_GUARD

BUILD = "npm run build"


@pytest.fixture(autouse=True)
def named(monkeypatch: pytest.MonkeyPatch) -> None:
    import atlas.tools.shell as tools

    name_cloud_computer()
    monkeypatch.setattr(tools, "_FIRST_WORDS", 0)


def _shell_calls(fake_openai: FakeOpenAI) -> int:
    """How many Shell calls the model made, each counted once though every later request
    carries it again."""
    called: set[str] = set()
    for body in fake_openai.requests:
        for item in conversation(body):
            if item.get("type") == "function_call" and item.get("name") == "Shell":
                called.add(str(item["call_id"]))
    return len(called)


def test_a_finished_background_command_tells_the_run_without_a_poll(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.background_command(BUILD, output="compiling\n")
    fake_openai.reply(ToolCall("Shell", {"command": BUILD, "block_until_ms": 0}))
    fake_openai.reply("The build is running; I'll say when it's done.")
    session = rpc.call("session.create")["session_id"]

    started = rpc.submit(session, "Build the site.")

    assert started[-1]["payload"]["text"] == "The build is running; I'll say when it's done."
    assert rpc.call("session.resume", {"session_id": session})["running"] is False
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert task["status"] == "waiting"
    requests = len(fake_openai.requests)

    fake_openai.reply("The build finished in 3 s.")
    fake_cloud_computer.end_command(BUILD, exit_code=0, output="compiling\nbuilt in 3s\n")
    told = rpc.events_until_complete(session_id=session)

    assert told[-1]["payload"]["text"] == "The build finished in 3 s."
    assert len(fake_openai.requests) == requests + 1
    note = task_note(fake_openai.requests[-1])
    assert BUILD in note
    assert "built in 3s" in note
    assert "exit 0" in note
    # Told, not polled: the model never asked about the command again.
    assert _shell_calls(fake_openai) == 1
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert task["status"] == "completed"
    time.sleep(1)
    assert len(fake_openai.requests) == requests + 1


def _read_after_its_end(fake_cloud_computer: FakeCloudComputer, reads_before: int) -> None:
    """Wait for the engine to read the command's receipt again once it has ended."""
    deadline = time.monotonic() + HANG_GUARD
    while _receipt_reads(fake_cloud_computer) <= reads_before:
        assert time.monotonic() < deadline, "the engine never read the ended command's receipt"
        time.sleep(0.05)
    time.sleep(0.2)


def _receipt_reads(fake_cloud_computer: FakeCloudComputer) -> int:
    return sum(1 for r in fake_cloud_computer.requests if r.path == "/terminal/status")


def test_a_run_still_working_hears_the_end_on_its_next_step(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    thinking = Hold()
    fake_cloud_computer.background_command(BUILD, output="compiling\n")
    fake_openai.reply(ToolCall("Shell", {"command": BUILD, "block_until_ms": 0}))
    fake_openai.reply(thinking, ToolCall("Shell", {"command": "ls"}, call_id="listing"))
    fake_openai.reply("The build passed and the folder is listed.")
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Build the site, then list it."})
    thinking.wait_reached()

    reads = _receipt_reads(fake_cloud_computer)
    fake_cloud_computer.end_command(BUILD, exit_code=2, output="compiling\nTypeError at app.ts\n")
    _read_after_its_end(fake_cloud_computer, reads)
    thinking.release()
    done = rpc.events_until_complete(session_id=session)

    assert done[-1]["payload"]["text"] == "The build passed and the folder is listed."
    [listing] = [
        item
        for item in fake_openai.requests[-1]["input"]
        if item.get("type") == "function_call_output" and item.get("call_id") == "listing"
    ]
    news = json.loads(listing["output"])["atlas_news"]
    assert any("TypeError at app.ts" in line and "exit 2" in line for line in news)
    assert "TypeError at app.ts" not in task_note(fake_openai.requests[-1])
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert task["status"] == "completed"


def test_a_watched_line_is_told_once_with_the_line_that_matched(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    serve = "npm run dev"
    fake_cloud_computer.background_command(serve, output="starting\n")
    fake_openai.reply(
        ToolCall(
            "Shell",
            {"command": serve, "block_until_ms": 0, "watch": "ready on http://"},
        )
    )
    fake_openai.reply("The dev server is starting.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Start the dev server and open it when it's up.")
    [start] = [r for r in fake_cloud_computer.requests if r.path == "/terminal/start"]
    assert start.body["watch"] == "ready on http://"
    requests = len(fake_openai.requests)

    fake_openai.reply("The dev server is up at localhost:5173.")
    fake_cloud_computer.print_line(serve, "compiled 12 modules")
    fake_cloud_computer.print_line(serve, "  ➜  ready on http://localhost:5173/")
    told = rpc.events_until_complete(session_id=session)

    assert told[-1]["payload"]["text"] == "The dev server is up at localhost:5173."
    note = task_note(fake_openai.requests[-1])
    assert "ready on http://localhost:5173/" in note
    assert "compiled 12 modules" not in note
    fake_cloud_computer.print_line(serve, "  ➜  ready on http://localhost:5174/")
    time.sleep(1.5)
    assert len(fake_openai.requests) == requests + 1
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (task["status"], task["wait_reason"]) == ("waiting", "background-command")


def test_news_after_the_users_stop_is_dropped_and_restarts_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.background_command(BUILD, output="compiling\n")
    fake_openai.reply(ToolCall("Shell", {"command": BUILD, "block_until_ms": 0}))
    fake_openai.reply("The build is running.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Build the site.")
    requests = len(fake_openai.requests)

    assert rpc.call("session.interrupt", {"session_id": session})["status"] == "interrupted"
    fake_cloud_computer.end_command(BUILD, exit_code=0, output="built in 3s\n")
    time.sleep(1.5)

    assert len(fake_openai.requests) == requests
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert task["status"] == "stopped"
    reads = _receipt_reads(fake_cloud_computer)
    time.sleep(1)
    assert _receipt_reads(fake_cloud_computer) == reads


def test_news_comes_from_the_saved_receipt_after_the_cloud_computer_comes_back(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.background_command(BUILD, output="compiling\n")
    fake_openai.reply(ToolCall("Shell", {"command": BUILD, "block_until_ms": 0}))
    fake_openai.reply("The build is running.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Build the site.")
    requests = len(fake_openai.requests)

    fake_cloud_computer.down = True
    fake_cloud_computer.end_command(BUILD, exit_code=0, output="compiling\nbuilt in 3s\n")
    time.sleep(1.5)
    assert len(fake_openai.requests) == requests
    fake_openai.reply("The build finished.")
    fake_cloud_computer.down = False
    told = rpc.events_until_complete(session_id=session)

    assert told[-1]["payload"]["text"] == "The build finished."
    assert "built in 3s" in task_note(fake_openai.requests[-1])


def test_reading_the_command_itself_still_works_and_is_not_told_again(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.background_command(BUILD, output="compiling\n")
    fake_openai.reply(ToolCall("Shell", {"command": BUILD, "block_until_ms": 0}))

    def ended_then_read(_body: object) -> dict[str, object]:
        fake_cloud_computer.end_command(BUILD, exit_code=0, output="compiling\nbuilt in 3s\n")
        [start] = [r for r in fake_cloud_computer.requests if r.path == "/terminal/start"]
        return {"shell_id": start.body["command_id"], "block_until_ms": 0}

    fake_openai.reply(ToolCall("AwaitShell", ended_then_read, call_id="read"))
    thinking = Hold()
    fake_openai.reply(thinking, ToolCall("Shell", {"command": "ls"}, call_id="listing"))
    fake_openai.reply("Built.")
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Build the site."})
    thinking.wait_reached()
    # Upkeep passes go by: the end the run read for itself is not followed or told again.
    time.sleep(1.5)
    thinking.release()
    rpc.events_until_complete(session_id=session)

    read = _output(fake_openai, "read")
    assert (read["status"], read["output"]) == ("completed", "compiling\nbuilt in 3s\n")
    assert "atlas_news" not in _output(fake_openai, "listing")
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert task["status"] == "completed"


def _output(fake_openai: FakeOpenAI, call_id: str) -> dict[str, object]:
    [item] = [
        item
        for item in fake_openai.requests[-1]["input"]
        if item.get("type") == "function_call_output" and item.get("call_id") == call_id
    ]
    return json.loads(item["output"])
