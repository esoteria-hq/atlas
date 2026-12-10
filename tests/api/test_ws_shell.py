"""Chat runs commands on the user's cloud computer for files and data."""

import hashlib
import json
import time
from contextlib import closing

import pytest

from atlas import paths
from atlas.store.db import connect
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.test_ws_browser_turns import stop
from tests.api.tool_runs import permitted_capabilities, run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.waits import HANG_GUARD

# A chat's own run streams no steps (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


@pytest.fixture(autouse=True)
def named() -> None:
    name_cloud_computer()


def test_chat_offers_shell_and_await_shell_with_the_cloud_computer(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    assert {"Shell", "AwaitShell"} <= set(permitted_capabilities(fake_openai, rpc))


def test_a_command_answers_its_exit_code_and_output(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.command("csvcut -c name leads.csv", exit_code=0, output="name\nPriya\n")

    called = run_tool(fake_openai, rpc, "Shell", {"command": "csvcut -c name leads.csv"})

    assert called.result == {
        "exit_code": 0,
        "output": "name\nPriya\n",
        "message": "Ran csvcut -c name leads.csv (exit 0).",
    }
    (request,) = [r for r in fake_cloud_computer.asked() if r.path.startswith("/terminal/")]
    assert request.path == "/terminal/start"
    assert len(request.body["command_id"]) == 64
    assert request.body == {
        "command_id": request.body["command_id"],
        "command": "csvcut -c name leads.csv",
        "timeout": 3600,
        "cli_logins": True,
        "session_id": called.session_id,
        "task_id": rpc.call("task.list", {"session_id": called.session_id})["tasks"][0]["id"],
        "epoch": 1,
        "trigger": "chat",
        "folder": "chats/Perform Shell with these requested arguments",
    }


def test_a_command_with_its_description_runs_and_only_the_command_reaches_the_computer(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.command("csvcut -c name leads.csv", exit_code=0, output="name\nPriya\n")
    call = {"command": "csvcut -c name leads.csv", "description": "Lists the leads' names."}

    called = run_tool(fake_openai, rpc, "Shell", call)

    assert called.result["exit_code"] == 0
    (request,) = [r for r in fake_cloud_computer.asked() if r.path.startswith("/terminal/")]
    assert request.body["command"] == "csvcut -c name leads.csv"
    assert "description" not in request.body


def test_a_command_runs_in_the_working_directory_it_names(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    run_tool(
        fake_openai,
        rpc,
        "Shell",
        {"command": "make report", "working_directory": "/data/home/Q3 reports"},
    )

    [start] = [r for r in fake_cloud_computer.asked() if r.path == "/terminal/start"]
    assert start.body["command"] == "cd '/data/home/Q3 reports' && make report"


def test_a_slow_command_moves_to_the_background_and_await_shell_waits_on_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.background_command("make build", output="compiling\n")

    moved = run_tool(fake_openai, rpc, "Shell", {"command": "make build", "block_until_ms": 2000})

    assert moved.result["status"] == "running"
    assert moved.result["finished"] is False
    assert "carries on in the background" in moved.result["message"]
    with closing(connect()) as database:
        followed = database.execute(
            "SELECT command FROM background_commands WHERE command_id=?",
            (moved.result["shell_id"],),
        ).fetchall()
    assert followed == [("make build",)]
    fake_cloud_computer.end_command("make build", exit_code=0, output="compiling\nbuilt\n")

    waited = run_tool(fake_openai, rpc, "AwaitShell", {"shell_id": moved.result["shell_id"]})

    assert waited.result["finished"] is True
    assert waited.result["exit_code"] == 0
    assert waited.result["output"] == "compiling\nbuilt\n"


def test_await_shell_answers_once_the_output_matches_its_pattern(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import atlas.tools.shell as tools

    monkeypatch.setattr(tools, "_FIRST_WORDS", 0)
    serve = "python3 -m http.server 8765"
    fake_cloud_computer.background_command(serve, output="Serving HTTP on 0.0.0.0 port 8765\n")
    started = run_tool(fake_openai, rpc, "Shell", {"command": serve, "block_until_ms": 0})

    waited = run_tool(
        fake_openai,
        rpc,
        "AwaitShell",
        {"shell_id": started.result["shell_id"], "pattern": r"port \d+$", "block_until_ms": 60_000},
    )

    assert waited.result["matched"] is True
    assert waited.result["finished"] is False


def test_a_command_that_ran_out_of_time_says_so(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.command("make report", exit_code=None, output="building…\n", timed_out=True)

    called = run_tool(fake_openai, rpc, "Shell", {"command": "make report"})

    assert called.result["message"] == "Ran make report: killed after 3600 s, its time limit."
    assert called.result["exit_code"] is None


def test_long_output_comes_back_as_its_start_and_end_and_is_saved_whole(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    lines = "".join(f"row {n}\n" for n in range(5_000))
    fake_cloud_computer.command("cat big.csv", exit_code=0, output=lines)

    result = run_tool(fake_openai, rpc, "Shell", {"command": "cat big.csv"}).result

    assert result["output"].startswith("row 0\nrow 1\n")
    assert result["output"].endswith("row 4998\nrow 4999")
    assert len(result["output"]) <= 12_100
    assert result["saved_as"].startswith("saved/shell-cat-big-csv-")
    assert result["note"].startswith("This is the start and end of a long text: lines 1–")


def test_stop_kills_the_sessions_commands_on_the_cloud_computer(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.hold = Hold()
    fake_openai.reply(ToolCall("Shell", {"command": "sleep 300"}, call_id="call-1"))
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "Wait a while"})
    fake_cloud_computer.hold.wait_reached()
    fake_cloud_computer.hold = None

    events = stop(rpc, session_id)

    step = next(event for event in events if event["type"] == "tool.complete")["payload"]
    assert step["summary"] == "Atlas stopped waiting for its cloud computer: you pressed Stop."
    stopping = [
        request for request in fake_cloud_computer.requests if request.path == "/terminal/stop"
    ]
    assert [request.body["session_id"] for request in stopping] == [session_id]


def test_a_run_that_only_used_shell_has_no_browser_to_let_go(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    run_tool(fake_openai, rpc, "Shell", {"command": "ls"})

    assert fake_cloud_computer.paths() == ["/terminal/start"]
    assert all(request.path != "/browser/release" for request in fake_cloud_computer.requests)


def test_a_background_command_answers_its_id_and_first_output_and_can_be_read_again(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import atlas.tools.shell as tools

    monkeypatch.setattr(tools, "_FIRST_WORDS", 0)
    serve = "python3 -m http.server 8765"
    fake_cloud_computer.command(serve, exit_code=None, output="Serving HTTP on 0.0.0.0 port 8765")

    started = run_tool(fake_openai, rpc, "Shell", {"command": serve, "block_until_ms": 0})

    assert "Serving HTTP" in started.result["output"]
    [start] = [r for r in fake_cloud_computer.asked() if r.path == "/terminal/start"]
    assert start.body["timeout"] == 3600
    assert start.body["cli_logins"] is True
    shell_id = started.result["shell_id"]
    read = run_tool(fake_openai, rpc, "AwaitShell", {"shell_id": shell_id, "block_until_ms": 0})
    assert read.result["shell_id"] == shell_id
    assert "Serving HTTP" in read.result["output"]
    run_tool(
        fake_openai,
        rpc,
        "AwaitShell",
        {"shell_id": shell_id, "stop": True, "block_until_ms": 0},
    )
    [stop] = [r for r in fake_cloud_computer.asked() if r.path == "/terminal/stop"]
    assert stop.body["command_id"] == shell_id


@pytest.mark.parametrize("failed_at", ["start", "status", "unknown"])
def test_lost_background_reply_keeps_its_receipt_identity_and_requires_reconciliation(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    monkeypatch: pytest.MonkeyPatch,
    failed_at: str,
) -> None:
    import atlas.tools.shell as tools
    from atlas.integrations.cloud_computer import CloudComputer, NoAnswer

    monkeypatch.setattr(tools, "_FIRST_WORDS", 0)
    attempts: list[str] = []

    async def lost_reply(self: CloudComputer, *args: object, **kwargs: object) -> dict[str, object]:
        attempts.append(failed_at)
        if failed_at == "unknown":
            return {"status": "unknown", "output": "The executor restarted."}
        raise NoAnswer("The start may have succeeded; its reply was lost.")

    method = "start_command" if failed_at == "start" else "command_status"
    monkeypatch.setattr(CloudComputer, method, lost_reply)
    fake_cloud_computer.command("sleep 30", exit_code=None, output="")
    fake_openai.reply(
        ToolCall("Shell", {"command": "sleep 30", "block_until_ms": 0}, call_id="lost-start")
    )
    fake_openai.reply("Do not repeat this command.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Start the local watcher in the background.")

    assert attempts == [failed_at]
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    identity = hashlib.sha256(f"{task['id']}\0lost-start".encode()).hexdigest()
    [step] = task["steps"]
    assert step["status"] == "uncertain"
    with closing(connect()) as database:
        (output,) = database.execute(
            "SELECT output FROM task_steps WHERE task_id=? AND call_id=?",
            (task["id"], "lost-start"),
        ).fetchone()
        followed = database.execute(
            "SELECT task_id FROM background_commands WHERE command_id=?", (identity,)
        ).fetchall()
    result = json.loads(output)
    assert result["shell_id"] == identity
    assert result["uncertain"] is True
    assert identity in result["error"]
    assert "told when it ends" in result["error"]
    assert followed == [(task["id"],)]
    assert task["wait_reason"] == "reconciliation"
    assert rpc.call("task.continue", {"task_id": task["id"]}) == {"accepted": False}


def test_a_routine_runs_its_commands_with_the_users_cli_logins(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    # The user's CLI logins (docs/adr/2026-10-31-one-home-folder-on-the-cloud-computer.md).
    fake_cloud_computer.command("gh pr list", exit_code=0, output="")
    fake_openai.reply(ToolCall("Shell", {"command": "gh pr list"}, call_id="routine-command"))
    fake_openai.reply("No pull requests.")
    routine = rpc.call(
        "routine.save",
        {
            "name": "Pull requests",
            "instruction": "List my pull requests",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *", "timezone": "UTC"},
        },
    )["routine"]["id"]

    task_id = rpc.call("routine.run", {"routine_id": routine})["task_id"]
    deadline = time.monotonic() + HANG_GUARD
    while rpc.call("task.list", {"task_id": task_id})["tasks"][0]["status"] != "completed":
        assert time.monotonic() < deadline, "the routine run never finished"
        time.sleep(0.02)

    [start] = [r for r in fake_cloud_computer.asked() if r.path == "/terminal/start"]
    assert start.body["command"] == "gh pr list"
    assert start.body["cli_logins"] is True


GITHUB_TOKEN = "gho_FakeGitHubTokenForTests0000000000000"
NPM_TOKEN = "npm_AbCdEfGhIjKlMnOpQrStUvWxYz0123456789"


def test_a_cli_login_token_a_command_prints_reaches_no_model_request_or_database(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    printed = f"{GITHUB_TOKEN}\n//registry.npmjs.org/:_authToken={NPM_TOKEN}\n"
    fake_cloud_computer.command("gh auth token; cat ~/.npmrc", exit_code=0, output=printed)

    called = run_tool(fake_openai, rpc, "Shell", {"command": "gh auth token; cat ~/.npmrc"})

    assert called.result["exit_code"] == 0
    sent = json.dumps(fake_openai.requests)
    stored = b"".join(
        path.read_bytes()
        for path in paths.database().parent.glob(paths.database().name + "*")
        if path.is_file()
    )
    for token in (GITHUB_TOKEN, NPM_TOKEN):
        assert token not in sent
        assert token.encode() not in stored


def test_the_home_folders_machine_path_reaches_the_model_as_a_tilde(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.command(
        "pwd && ls /data/home/uploads",
        exit_code=0,
        output="/data/home/chats/Acme\n/data/home/uploads/deck.pdf\n/data/homework/x\n",
    )

    called = run_tool(fake_openai, rpc, "Shell", {"command": "pwd && ls /data/home/uploads"})

    assert called.result["output"] == "~/chats/Acme\n~/uploads/deck.pdf\n/data/homework/x\n"


def test_long_background_shell_output_marks_truncation_and_saves_whole(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import atlas.tools.shell as tools

    monkeypatch.setattr(tools, "_FIRST_WORDS", 0)
    serve = "python3 -m http.server 8765"
    big = "START-MARKER\n" + ("x" * 15_000) + "\nEND-MARKER"
    fake_cloud_computer.command(serve, exit_code=None, output=big)

    started = run_tool(fake_openai, rpc, "Shell", {"command": serve, "block_until_ms": 0})
    shell_id = started.result["shell_id"]
    read = run_tool(fake_openai, rpc, "AwaitShell", {"shell_id": shell_id, "block_until_ms": 0})

    assert "END-MARKER" in read.result["output"]
    assert "START-MARKER" not in read.result["output"]
    assert "Showing the last" in read.result["note"]
    assert read.result["saved_as"].startswith("saved/")
