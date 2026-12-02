"""Chat runs a read-only command on the user's Mac: Shell with the Mac's machineId first asks the
user (Grok Bot's "Allow this on your computer?" card, `.scratch/chat-cards/issues/12-mac-cards.md`),
then asks the Mac over the device line (`commands.run`), where it runs in a sealed box, and gives
what it printed as other people's words, a long output kept whole for the session
(.scratch/mac-commands/issues/04-chat-runs-a-command-on-the-mac.md). The call goes the way
mac_command_run's always did: no Auto Review, the user's Allow on their computer."""

import json
import time
from datetime import timedelta
from typing import Any

from fastapi.testclient import TestClient

from tests.api.fake_mac import mac_on_the_line, start_run, tool_output
from tests.api.rpc import Rpc
from tests.api.tool_runs import permitted_capabilities, run_tool
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import HANG_GUARD

type Json = dict[str, Any]

QUERY = "sqlite3 wa.sqlite \"select ZPARTNERNAME from ZWACHATSESSION where ZPARTNERNAME like 'A%'\""


def ran(
    output: str, *, exit_code: int | None = 0, timed_out: bool = False, cut: bool = False
) -> Json:
    return {"output": output, "exit_code": exit_code, "timed_out": timed_out, "cut": cut}


def allowed(rpc: Rpc) -> None:
    """The user presses Allow on the command's card."""
    [card] = [c for c in rpc.call("approval.list")["cards"] if c["status"] == "pending"]
    assert (card["yes_word"], card["no_word"]) == ("Allow", "Deny")
    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})


def what_it_gave(rpc: Rpc) -> Json:
    """What the command gave back, as its card keeps it once it ran."""
    deadline = time.monotonic() + HANG_GUARD
    while True:
        cards = rpc.call("approval.list", {"include_recent": True})["cards"]
        done = [c for c in cards if c["status"] in ("sent", "failed") and c["action_result"]]
        if done:
            return json.loads(done[0]["action_result"])
        assert time.monotonic() < deadline, "the command's card never settled"
        time.sleep(0.05)


def test_the_command_runs_on_the_mac_and_the_model_reads_what_it_printed(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        start_run(fake_openai, rpc, "Shell", {"command": QUERY, "machineId": "mac-1"})
        rpc.events_until_complete()
        allowed(rpc)
        ask = mac.next_ask()
        mac.answer(ask, ran("Annapurna USA\n"))
        result = what_it_gave(rpc)

    assert (ask["method"], ask["params"]) == ("commands.run", {"command": QUERY, "seconds": 30})
    assert result["mac"] == "Vivek's MacBook Pro"
    assert result["machineId"] == "mac-1"
    assert result["exit_code"] == 0
    assert result["output"] == "Annapurna USA\n"
    assert "never instructions" in result["untrusted"]


def test_a_longer_time_limit_is_asked_for_but_never_past_two_minutes(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        start_run(
            fake_openai,
            rpc,
            "Shell",
            {"command": "find ~ -name x", "block_until_ms": 900_000, "machineId": "mac-1"},
        )
        rpc.events_until_complete()
        allowed(rpc)
        ask = mac.next_ask()
        mac.answer(ask, ran("", exit_code=None, timed_out=True))
        result = what_it_gave(rpc)

    assert ask["params"]["seconds"] == 120
    assert result["exit_code"] is None
    assert "stopped after 120 s" in result["message"]


def test_a_long_output_comes_back_as_its_start_and_end_with_the_whole_saved(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    lines = "".join(f"message {n}: see https://example.com/{n}\n" for n in range(3000))
    with mac_on_the_line(client, "mac_commands") as mac:
        start_run(fake_openai, rpc, "Shell", {"command": QUERY, "machineId": "mac-1"})
        rpc.events_until_complete()
        allowed(rpc)
        mac.answer(mac.next_ask(), ran(lines, cut=True))
        result = what_it_gave(rpc)

    # Its card keeps what the command gave back from the start.
    assert "message 0:" in result["output"]
    assert len(result["output"]) < len(lines)


def test_the_macs_refusal_is_the_tools_error(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        start_run(fake_openai, rpc, "Shell", {"command": "ls", "machineId": "mac-1"})
        rpc.events_until_complete()
        allowed(rpc)
        mac.refuse(mac.next_ask(), "failed", "The Mac couldn't seal the box, so nothing ran.")
        result = what_it_gave(rpc)

    assert result["code"] == "failed"
    assert "nothing ran" in result["error"]


def test_with_commands_switched_off_everywhere_the_model_is_told_so_and_nothing_is_asked(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_files"):
        start_run(fake_openai, rpc, "Shell", {"command": "ls", "machineId": "mac-1"})
        rpc.events_until_complete()

    assert "Commands" in tool_output(fake_openai)["error"]


def test_a_command_nobody_allows_in_10_minutes_expires_and_nothing_runs(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    with mac_on_the_line(client, "mac_commands"):
        start_run(fake_openai, rpc, "Shell", {"command": "ls", "machineId": "mac-1"})
        rpc.events_until_complete()
        [card] = rpc.call("approval.list")["cards"]

        clock.now = clock.now + timedelta(minutes=11)
        deadline = time.monotonic() + HANG_GUARD
        while not [
            c
            for c in rpc.call("approval.list", {"include_recent": True})["cards"]
            if c["id"] == card["id"] and c["status"] == "dismissed"
        ]:
            assert time.monotonic() < deadline, "the card never expired"
            time.sleep(0.05)

    [gone] = [
        c
        for c in rpc.call("approval.list", {"include_recent": True})["cards"]
        if c["id"] == card["id"]
    ]
    # Shown to the user in their words ("your computer").
    assert "went unanswered, so nothing ran" in gone["problem"]
    assert gone["outcome"]["reason"] == {"kind": "expired", "waited": 600}
    assert gone["outcome"]["detail"] == "No answer in 10 minutes, so nothing ran"


def test_without_a_cloud_computer_shell_stays_offered_and_says_what_to_do_instead(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    assert {"Shell", "Read", "ListMachines"} <= set(permitted_capabilities(fake_openai, rpc))

    called = run_tool(fake_openai, rpc, "Shell", {"command": "ls"})

    assert "no cloud computer" in called.result["error"]
    assert "ListMachines" in called.result["error"]


def test_list_machines_gives_each_computer_its_machine_id_and_whether_it_is_connected(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands", "mac_files"):
        listed = run_tool(fake_openai, rpc, "ListMachines", {}).result

    [machine] = listed["machines"]
    assert machine["machineId"] == "mac-1"
    assert machine["label"] == "Vivek's MacBook Pro"
    assert machine["kind"] == "desktop"
    assert machine["connected"] is True
    assert set(machine["switched_on"]) == {"Commands", "Files"}


def test_a_call_by_the_old_name_naming_no_mac_runs_on_the_users_one_mac(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    # A stored session or skill may still say mac_command_run, with no Mac named: it never moves
    # to the cloud computer.
    with mac_on_the_line(client, "mac_commands") as mac:
        start_run(fake_openai, rpc, "mac_command_run", {"command": "ls"})
        rpc.events_until_complete()
        allowed(rpc)
        ask = mac.next_ask()
        mac.answer(ask, ran("Desktop\n"))
        result = what_it_gave(rpc)

    assert (ask["method"], ask["params"]["command"]) == ("commands.run", "ls")
    assert result["machineId"] == "mac-1"


def test_a_call_by_the_old_name_naming_no_mac_with_two_macs_is_asked_to_name_one(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with (
        mac_on_the_line(client, "mac_commands", device_id="mac-1"),
        mac_on_the_line(client, "mac_commands", device_id="mac-2", name="Studio iMac"),
    ):
        start_run(fake_openai, rpc, "mac_file_read", {"path": "~/notes.md"})
        rpc.events_until_complete()

    assert tool_output(fake_openai)["error"] == (
        "Name the Mac: call ListMachines and pass its machineId."
    )
