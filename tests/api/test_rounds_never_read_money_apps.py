"""A Round never reads the user's money apps: it doesn't list them among the apps it goes over, a
money app alone gives it nothing to go over, it is offered no money tool, and a read of one in a
Round's work, its Subagents' included, is refused before the app hears of it. Only the user
asking, or a routine they set up, reads them
(docs/adr/2026-11-18-the-round-never-reads-money-apps.md)."""

import json
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.store import heartbeat_file
from tests.api.finance_chat import connect_brex
from tests.api.rpc import Rpc
from tests.api.test_rounds import ROUNDS, at, openings, quiet, wait_rounds, wait_until
from tests.fakes.clock import MovableClock
from tests.fakes.fake_brex import BrexUser, FakeBrex
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent

PRIYA = BrexUser("bu-priya", "priya@acme.com", "Priya", "Rao")
READ = {
    "app": "brex",
    "action": "expenses_list",
    "arguments": {"from_date": "2026-10-05", "to_date": "2026-10-09"},
}


@pytest.fixture
def clock() -> MovableClock:
    # Night in UTC, so the engine's first pass has no round to do.
    return MovableClock(datetime(2026, 10, 9, 3, 0, tzinfo=UTC))


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"rounds", "tidy_up"}}


def tool_output(fake: FakeOpenAI, call_id: str) -> dict[str, Any]:
    """What the tool call `call_id` gave back to the model."""
    for body in fake.requests:
        for part in body["input"]:
            if part.get("type") == "function_call_output" and part.get("call_id") == call_id:
                return json.loads(part["output"])
    raise AssertionError(f"no output for {call_id}")


def answered(fake: FakeOpenAI, call_id: str) -> bool:
    return any(
        part.get("type") == "function_call_output" and part.get("call_id") == call_id
        for body in fake.requests
        for part in body["input"]
    )


def test_a_round_never_lists_a_money_app_and_its_read_never_reaches_it(
    rpc: Rpc,
    browser: TestClient,
    fake_brex: FakeBrex,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    config.save_rep_timezone("UTC")
    heartbeat_file.add("Tell me if a big customer goes quiet")
    connect_brex(rpc, browser, fake_brex, PRIYA)
    calls = len(fake_brex.tool_calls)
    fake_openai.reply(ToolCall("ListFinanceActions", {}, call_id="list"))
    fake_openai.reply(ToolCall("RunFinanceRead", READ, call_id="read"))
    fake_openai.reply("Nothing needs the user.")

    clock.now = at(9)
    [opening] = wait_rounds(fake_openai, 1)
    wait_until(lambda: answered(fake_openai, "read"))

    # Brex is the only app connected, so the round lists none to go over, and it isn't offered
    # the money tools: a call of one runs nothing.
    assert "Connected apps" not in opening and "Brex: never looked at" not in opening
    assert "error" in tool_output(fake_openai, "list")
    assert "error" in tool_output(fake_openai, "read")
    assert len(fake_brex.tool_calls) == calls


def test_a_rounds_subagent_never_reads_a_money_app_either(
    rpc: Rpc,
    browser: TestClient,
    fake_brex: FakeBrex,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    config.save_rep_timezone("UTC")
    heartbeat_file.add("Tell me if a big customer goes quiet")
    connect_brex(rpc, browser, fake_brex, PRIYA)
    calls = len(fake_brex.tool_calls)

    def assigned(body: dict[str, Any]) -> bool:
        return "Your assignment:" in prompt_sent(body)

    fake_openai.reply(
        ToolCall(
            "Task",
            {"subagent_type": "executor", "description": "Spend", "prompt": "Read Brex spend"},
        )
    )
    fake_openai.reply("Handed off.")
    found = {"namespace": "finance", "toolName": "RunFinanceRead", "arguments": READ}
    fake_openai.reply(ToolCall("CallDynamicTool", found, call_id="child-read"), when=assigned)
    fake_openai.reply("Couldn't read Brex.", when=assigned)
    fake_openai.reply("Nothing needs the user.")

    clock.now = at(9)
    wait_rounds(fake_openai, 1)
    wait_until(lambda: answered(fake_openai, "child-read"))

    # A Round's Subagent finds its tools in the Round's catalog, which has no money tool.
    assert (
        "not in this execution's permitted catalog"
        in tool_output(fake_openai, "child-read")["error"]
    )
    assert len(fake_brex.tool_calls) == calls


def test_a_money_app_alone_gives_a_round_nothing_to_go_over(
    rpc: Rpc,
    browser: TestClient,
    fake_brex: FakeBrex,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    config.save_rep_timezone("UTC")
    heartbeat_file.forget()
    connect_brex(rpc, browser, fake_brex, PRIYA)

    clock.now = at(10)
    quiet()

    assert not [body for body in fake_openai.requests if ROUNDS in prompt_sent(body)]
    assert openings(fake_openai) == []


def test_a_money_apps_health_says_atlas_reads_it_only_when_asked(
    rpc: Rpc, browser: TestClient, fake_brex: FakeBrex
) -> None:
    connect_brex(rpc, browser, fake_brex, PRIYA)

    sources = rpc.call("source.list")
    [brex] = [s for s in sources["connections"] if s["provider"] == "brex"]
    [hubspot] = [c for c in sources["catalogue"] if c["provider"] == "hubspot"]

    assert brex["reason"] == (
        "This app doesn't tell Atlas of changes, and Atlas never reads it on its rounds. Atlas "
        "reads it when you ask, at the time a routine you set up says, or while working on news "
        "from your other apps."
    )
    assert "Atlas reads it on its rounds" in hubspot["reason"]
