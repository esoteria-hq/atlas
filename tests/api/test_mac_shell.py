"""Chat runs commands that change the user's computer (`mac_shell`)."""

import json
import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.fake_mac import FakeMac, mac_on_the_line, start_run, tool_output
from tests.api.rpc import Rpc
from tests.api.tool_results import result_item
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.fakes.reviewer import blocked, review
from tests.waits import HANG_GUARD, until

type Json = dict[str, Any]

INSTALL = "npm install --save-dev prettier"


def ran(output: str, *, exit_code: int | None = 0, job_id: str | None = None) -> Json:
    return {
        "output": output,
        "exit_code": exit_code,
        "timed_out": False,
        "cut": False,
        "job_id": job_id,
        "running": job_id is not None,
    }


def waiting_card(rpc: Rpc) -> Json:
    [card] = [c for c in rpc.call("approval.list")["cards"] if c["status"] == "pending"]
    return card


def settled_result(rpc: Rpc) -> Json:
    deadline = time.monotonic() + HANG_GUARD
    while True:
        cards = rpc.call("approval.list", {"include_recent": True})["cards"]
        done = [
            c for c in cards if c["status"] in ("sent", "failed") and c["body"].get("action_result")
        ]
        if done:
            return json.loads(done[0]["body"]["action_result"])
        assert time.monotonic() < deadline, "the command's card never settled"
        time.sleep(0.05)


def mode(rpc: Rpc) -> str:
    [computer] = rpc.call("mac_execution.list")["computers"]
    return str(computer["mode"])


def test_asking_every_time_shows_the_commands_card_and_allow_once_runs_it(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        start_run(fake_openai, rpc, "RunComputerCommand", {"command": INSTALL, "cwd": "~/site"})
        rpc.events_until_complete()
        card = waiting_card(rpc)
        rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
        ask = mac.next_ask()
        mac.answer(ask, ran("added 1 package\n"))
        result = settled_result(rpc)

    assert (card["yes_word"], card["no_word"]) == ("Allow once", "Deny")
    assert card["heading"] == "Allow Atlas to run a command on your Mac?"
    assert card["always_allow"] is True
    assert card["never_allow"] is True
    assert ask["method"] == "commands.shell"
    assert ask["params"] == {
        "command": INSTALL,
        "seconds": 60,
        "background": False,
        "cwd": "~/site",
    }
    assert (result["exit_code"], result["output"]) == (0, "added 1 package\n")
    assert result["computer"] == "Rowan's MacBook Pro"
    assert mode(rpc) == "ask"


@pytest.mark.parametrize(("platform", "computer"), [("windows", "PC"), ("linux", "computer")])
def test_a_commands_card_names_the_computer_it_goes_to(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, platform: str, computer: str
) -> None:
    with mac_on_the_line(client, "mac_commands", device_id="pc-1", platform=platform):
        start_run(fake_openai, rpc, "RunComputerCommand", {"command": INSTALL})
        rpc.events_until_complete()
        card = waiting_card(rpc)

    assert card["heading"] == f"Allow Atlas to run a command on your {computer}?"


def test_a_command_on_a_pc_comes_back_naming_the_pc_as_the_computer_never_a_mac(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(
        client, "mac_commands", device_id="pc-1", name="Rowan's PC", platform="windows"
    ) as pc:
        rpc.call("mac_execution.set", {"device_id": "pc-1", "mode": "always"})
        start_run(fake_openai, rpc, "RunComputerCommand", {"command": "hostname"})
        pc.answer(pc.next_ask(), ran("ROWAN-PC\r\n"))
        rpc.events_until_complete()

    said = tool_output(fake_openai)
    assert said["computer"] == "Rowan's PC"
    assert "mac" not in said


def test_a_call_by_the_old_name_run_mac_command_still_runs_on_the_computer(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands", device_id="pc-1", platform="windows") as pc:
        rpc.call("mac_execution.set", {"device_id": "pc-1", "mode": "always"})
        start_run(fake_openai, rpc, "RunMacCommand", {"command": "hostname"})
        ask = pc.next_ask()
        pc.answer(ask, ran("ROWAN-PC\r\n"))
        rpc.events_until_complete()

    assert (ask["method"], ask["params"]["command"]) == ("commands.shell", "hostname")
    assert tool_output(fake_openai)["exit_code"] == 0


def test_always_allow_on_the_card_runs_it_and_lets_later_commands_go_through_auto_review(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        start_run(fake_openai, rpc, "RunComputerCommand", {"command": INSTALL})
        rpc.events_until_complete()
        card = waiting_card(rpc)
        rpc.call("approval.decide", {"approval_id": card["id"], "decision": "always_allow"})
        mac.answer(mac.next_ask(), ran("ok\n"))
        settled_result(rpc)
        assert mode(rpc) == "always"

        fake_openai.reply(
            ToolCall("RunComputerCommand", {"command": "git status"}, call_id="call-2")
        )
        fake_openai.reply("Done.")
        session = rpc.call("session.create")["session_id"]
        rpc.call("prompt.submit", {"session_id": session, "text": "What's changed in the repo?"})
        ask = mac.next_ask()
        mac.answer(ask, ran("clean\n"))
        rpc.events_until_complete()

    assert ask["params"]["command"] == "git status"
    assert [c for c in rpc.call("approval.list")["cards"] if c["status"] == "pending"] == []


def test_always_allowed_a_command_nobody_asked_for_still_gets_auto_reviews_card(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands"):
        rpc.call("mac_execution.set", {"device_id": "mac-1", "mode": "always"})
        review(fake_openai, blocked("Nobody asked to publish the package.", None))
        start_run(fake_openai, rpc, "RunComputerCommand", {"command": "npm publish"})
        rpc.events_until_complete()

    assert tool_output(fake_openai)["category"] == "auto_review_blocked"


def test_allow_once_on_a_blocked_command_runs_it_on_the_computer_it_was_blocked_for(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    reason = "Nobody asked to publish the package."
    publish = {"command": "npm publish"}
    with mac_on_the_line(client, "mac_commands") as mac:
        rpc.call("mac_execution.set", {"device_id": "mac-1", "mode": "always"})
        fake_openai.reply(ToolCall("RunComputerCommand", publish, call_id="call-1"))
        review(fake_openai, blocked(reason, None), blocked(reason, None))
        retry = {**publish, "request_approval": True, "block_reason": reason}
        fake_openai.reply(ToolCall("RunComputerCommand", retry, call_id="call-2"))
        fake_openai.reply("It waits for you.")
        rpc.submit(rpc.call("session.create")["session_id"], "Publish the package")
        card = waiting_card(rpc)
        with mac_on_the_line(client, "mac_commands", device_id="pc-2", name="Work PC") as pc:
            rpc.call("mac_execution.set", {"device_id": "pc-2", "mode": "never"})
            fake_openai.reply("Published.")
            rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
            ask = mac.next_ask()
            mac.answer(ask, ran("published\n"))
            rpc.events_until_complete()
            nothing_on_the_pc = pc.asks_nothing_for(0.3)

    assert ask["params"]["command"] == "npm publish"
    assert nothing_on_the_pc


def test_never_on_the_card_runs_nothing_and_never_allow_refuses_from_then_on(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        start_run(fake_openai, rpc, "RunComputerCommand", {"command": INSTALL})
        rpc.events_until_complete()
        card = waiting_card(rpc)
        rpc.call("approval.decide", {"approval_id": card["id"], "decision": "never"})
        assert mode(rpc) == "never"
        cards = rpc.call("approval.list", {"include_recent": True})["cards"]
        [never] = [c for c in cards if c["id"] == card["id"]]
        assert never["lifecycle"]["problem"] == (
            "You chose Never allow for commands on that computer, so nothing ran, and none will"
            " until Execution is changed in the Commands window (Connectors, Add an app, the"
            " Commands tile)."
        )

        fake_openai.reply(ToolCall("RunComputerCommand", {"command": INSTALL}, call_id="call-2"))
        fake_openai.reply("Done.")
        rpc.submit(rpc.call("session.create")["session_id"], "Install prettier again")
        nothing_asked = mac.asks_nothing_for(0.3)

    refused = json.loads(result_item(fake_openai, "call-2")["output"])["error"]
    assert "Never allow" in refused
    assert "change Execution in Atlas there, in the Commands window" in refused
    assert nothing_asked


def test_the_floor_refuses_a_deleting_command_before_any_card_in_every_mode(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        for each in ("ask", "always"):
            rpc.call("mac_execution.set", {"device_id": "mac-1", "mode": each})
            start_run(fake_openai, rpc, "RunComputerCommand", {"command": "rm -rf ~/Documents/old"})
            rpc.events_until_complete()
            assert "deletes files for good" in tool_output(fake_openai)["error"]
        nothing_asked = mac.asks_nothing_for(0.3)

    assert [c for c in rpc.call("approval.list")["cards"] if c["status"] == "pending"] == []
    assert nothing_asked


def test_an_in_place_substitution_reaches_the_mac_and_code_perl_would_run_is_refused(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        rpc.call("mac_execution.set", {"device_id": "mac-1", "mode": "always"})
        start_run(
            fake_openai,
            rpc,
            "RunComputerCommand",
            {"command": "perl -pe 's/(?{unlink \"f\"})//' a"},
        )
        rpc.events_until_complete()
        refused = tool_output(fake_openai)
        nothing_asked = mac.asks_nothing_for(0.3)

        edit = "cd ~/code/demo-billing && perl -pi -e 's/\\bbiling\\b/billing/g' README.md"
        start_run(fake_openai, rpc, "RunComputerCommand", {"command": edit})
        ask = mac.next_ask()
        mac.answer(ask, ran(""))
        rpc.events_until_complete()

    assert refused["error"].startswith("Atlas can't check what")
    assert "deletes files for good" not in refused["error"]
    assert nothing_asked
    assert ask["params"]["command"] == edit


def test_a_background_job_is_checked_until_its_pattern_shows_then_stopped(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        rpc.call("mac_execution.set", {"device_id": "mac-1", "mode": "always"})
        fake_openai.reply(
            ToolCall(
                "RunComputerCommand", {"command": "npm run dev", "background": True}, call_id="c1"
            )
        )
        fake_openai.reply(
            ToolCall("CheckComputerCommand", {"job_id": "job-1", "pattern": "ready"}, call_id="c2")
        )
        fake_openai.reply(ToolCall("StopComputerCommand", {"job_id": "job-1"}, call_id="c3"))
        fake_openai.reply("Done.")
        session = rpc.call("session.create")["session_id"]
        rpc.call("prompt.submit", {"session_id": session, "text": "Start the dev server"})
        started = _answered(mac, ran("starting\n", exit_code=None, job_id="job-1"))
        checked = _answered(
            mac, {"output": "starting\nready\n", "running": True, "exit_code": None, "cut": False}
        )
        stopped = _answered(
            mac, {"output": "starting\nready\n", "running": False, "exit_code": None, "cut": False}
        )
        rpc.events_until_complete()

    assert (started["method"], started["params"]["background"]) == ("commands.shell", True)
    assert (checked["method"], checked["params"]["pattern"]) == ("commands.check", "ready")
    assert (stopped["method"], stopped["params"]) == ("commands.stop", {"job_id": "job-1"})


def test_a_stop_the_mac_took_without_answering_may_or_may_not_have_happened(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        start_run(fake_openai, rpc, "StopComputerCommand", {"job_id": "job-1"})
        assert mac.next_ask()["method"] == "commands.stop"
    rpc.events_until_complete()

    said = tool_output(fake_openai)
    assert said["uncertain"] is True
    assert "may or may not have happened" in said["error"]


def _answered(mac: FakeMac, answer: Json) -> Json:
    ask = mac.next_ask()
    mac.answer(ask, answer)
    return ask


def test_stop_cancels_a_foreground_command_running_on_the_mac(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        rpc.call("mac_execution.set", {"device_id": "mac-1", "mode": "always"})
        session = start_run(fake_openai, rpc, "RunComputerCommand", {"command": "sleep 60"})
        ask = mac.next_ask()
        stop = rpc.send("session.interrupt", {"session_id": session})
        cancelled = mac.next_cancel()
        frames = [rpc.frame()]
        while frames[-1].get("params", {}).get("type") != "message.complete":
            frames.append(rpc.frame())

    assert (ask["method"], cancelled) == ("commands.shell", ask["id"])
    assert next(f for f in frames if f.get("id") == stop)["result"] == {"status": "interrupted"}


def test_stop_sends_commands_stop_for_a_background_mac_shell_job_even_with_commands_off(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        rpc.call("mac_execution.set", {"device_id": "mac-1", "mode": "always"})
        fake_openai.reply(
            ToolCall(
                "RunComputerCommand", {"command": "npm run dev", "background": True}, call_id="c1"
            )
        )
        fake_openai.reply("Dev server running.")
        session = rpc.call("session.create")["session_id"]
        rpc.call("prompt.submit", {"session_id": session, "text": "Start the dev server"})
        _answered(mac, ran("starting\n", exit_code=None, job_id="job-bg-1"))
        rpc.events_until_complete()
        mac.switch()

        pressed = rpc.send("session.interrupt", {"session_id": session})
        stop_ask = mac.next_ask()
        mac.answer(
            stop_ask, {"output": "starting\n", "running": False, "exit_code": None, "cut": False}
        )
        answer = rpc.answer(pressed)
        nothing_more = mac.asks_nothing_for(0.3)

    assert answer == {"status": "interrupted"}
    assert (stop_ask["method"], stop_ask["params"]) == ("commands.stop", {"job_id": "job-bg-1"})
    assert nothing_more


def test_task_stop_sends_commands_stop_for_a_background_mac_shell_job(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        rpc.call("mac_execution.set", {"device_id": "mac-1", "mode": "always"})
        hold = Hold()
        fake_openai.reply(
            ToolCall(
                "RunComputerCommand", {"command": "npm run dev", "background": True}, call_id="c1"
            )
        )
        fake_openai.reply("Still watching ", hold, "done.")
        session = rpc.call("session.create")["session_id"]
        rpc.call("prompt.submit", {"session_id": session, "text": "Start the dev server"})
        _answered(mac, ran("starting\n", exit_code=None, job_id="job-bg-2"))
        hold.wait_reached()
        [task] = rpc.call("task.list", {"session_id": session})["tasks"]

        pressed = rpc.send("task.stop", {"task_id": task["id"]})
        stop_ask = mac.next_ask()
        mac.answer(
            stop_ask, {"output": "starting\n", "running": False, "exit_code": None, "cut": False}
        )
        answer = rpc.answer(pressed)
        rpc.events_until_complete()

    assert answer == {"accepted": True}
    assert (stop_ask["method"], stop_ask["params"]) == ("commands.stop", {"job_id": "job-bg-2"})


def test_stop_cancels_an_approved_run_computer_command_card_on_the_mac(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        session = start_run(fake_openai, rpc, "RunComputerCommand", {"command": "sleep 60"})
        rpc.events_until_complete()
        card = waiting_card(rpc)
        rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
        ask = mac.next_ask()

        answer = rpc.call("session.interrupt", {"session_id": session})
        cancelled = mac.next_cancel()
        listed = until(
            lambda: next(
                (
                    c
                    for c in rpc.call("approval.list", {"include_recent": True})["cards"]
                    if c["id"] == card["id"] and c["status"] != "sending"
                ),
                None,
            )
        )

    assert answer == {"status": "interrupted"}
    assert (ask["method"], cancelled) == ("commands.shell", ask["id"])
    assert listed["status"] == "unknown"


def test_task_stop_cancels_an_approved_run_computer_command_card_on_the_mac(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        session = start_run(fake_openai, rpc, "RunComputerCommand", {"command": "sleep 60"})
        rpc.events_until_complete()
        [task] = rpc.call("task.list", {"session_id": session})["tasks"]
        card = waiting_card(rpc)
        rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
        ask = mac.next_ask()

        answer = rpc.call("task.stop", {"task_id": task["id"]})
        cancelled = mac.next_cancel()
        listed = until(
            lambda: next(
                (
                    c
                    for c in rpc.call("approval.list", {"include_recent": True})["cards"]
                    if c["id"] == card["id"] and c["status"] != "sending"
                ),
                None,
            )
        )

    assert answer == {"accepted": True}
    assert (ask["method"], cancelled) == ("commands.shell", ask["id"])
    assert listed["status"] == "unknown"
