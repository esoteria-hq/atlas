"""A saved routine's run is under the one-run-per-deal rule for what it acts on
(docs/adr/2026-11-15-one-run-per-open-item.md): its reply on a thread a Wake-up is working waits
for that Wake-up, and a Wake-up for a thread the routine's run acted on waits for that run. What
it only reads holds nothing, so a report that reads every Open item never stops Atlas's own work,
and the user's chat still never waits (`test_one_run_per_open_item`)."""

import json
from typing import Any

from fastapi.testclient import TestClient

from tests.api import test_one_run_per_open_item as one_run
from tests.api.open_item_writes import file_call
from tests.api.rpc import Rpc
from tests.api.test_one_run_per_open_item import (
    DANA,
    ORDER_FORM,
    a_reply_on,
    about,
    arrives,
    connected,
    only_open_item,
    output_of,
    requests_of,
    wake_ups_on,
)
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.fakes.side_calls import is_side_call
from tests.waits import quiet_for, until

clock = one_run.clock
app_options = one_run.app_options

type Body = dict[str, Any]

CHASE = "Chase every deal that has gone quiet for a week"


def the_routines_run(body: Body) -> bool:
    return CHASE in json.dumps(body.get("input")) and not is_side_call(body)


def its_requests(fake_openai: FakeOpenAI) -> list[int]:
    return [n for n, body in enumerate(fake_openai.requests) if the_routines_run(body)]


def a_routine(rpc: Rpc) -> str:
    return str(
        rpc.call(
            "routine.save",
            {
                "name": "Quiet deals",
                "instruction": CHASE,
                "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
            },
        )["routine"]["id"]
    )


def test_a_routines_reply_waits_for_the_wake_up_working_that_thread(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = connected(rpc, browser, fake_google, fake_openai)
    routine = a_routine(rpc)
    dana = Hold()
    fake_openai.reply(dana, "Dana's email is read.", when=about(DANA))
    arrives(fake_google, clock, account, "dana-thread", DANA)
    dana.wait_reached()
    try:
        fake_openai.reply(a_reply_on("dana-thread", "first-try"), when=the_routines_run)
        fake_openai.reply(a_reply_on("dana-thread", "second-try"), when=the_routines_run)
        fake_openai.reply("Dana has a nudge waiting for your Send.", when=the_routines_run)
        rpc.call("routine.run", {"routine_id": routine})
        until(lambda: its_requests(fake_openai))
        assert quiet_for(1, lambda: len(its_requests(fake_openai)) > 1), (
            "the routine's run drafted on the thread a Wake-up was working"
        )
        assert rpc.call("approval.list")["cards"] == []
    finally:
        dana.release()

    carried_on = until(lambda: its_requests(fake_openai)[1:])
    assert max(requests_of(fake_openai, DANA)) < min(carried_on)
    said = output_of(fake_openai, "first-try")
    assert "dana-thread" in said["error"] and "other work of Atlas" in said["error"], said
    assert until(lambda: len(rpc.call("approval.list")["cards"]) == 1)


def test_a_wake_up_waits_for_the_routines_run_that_acted_on_its_thread(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = connected(rpc, browser, fake_google, fake_openai)
    fake_openai.reply("Dana's email is read.", when=about(DANA))
    arrives(fake_google, clock, account, "dana-thread", DANA)
    assert until(lambda: wake_ups_on("dana-thread") == [("completed", None)])
    routine = a_routine(rpc)
    working = Hold()
    kickoff = "Kickoff for the pilot"
    fake_openai.reply(a_reply_on("dana-thread"), when=the_routines_run)
    fake_openai.reply(working, "Dana has a nudge waiting for your Send.", when=the_routines_run)
    fake_openai.reply("Dana's kickoff email is read.", when=about(kickoff))

    rpc.call("routine.run", {"routine_id": routine})
    working.wait_reached()
    try:
        arrives(fake_google, clock, account, "dana-thread", kickoff)
        until(lambda: len(wake_ups_on("dana-thread")) == 2)
        assert quiet_for(1, lambda: requests_of(fake_openai, kickoff)), (
            "a new email's Wake-up ran beside the routine's run that drafted on its thread"
        )
        assert wake_ups_on("dana-thread")[1] == ("ready", None)
    finally:
        working.release()

    assert max(its_requests(fake_openai)) < min(until(lambda: requests_of(fake_openai, kickoff)))


def test_a_routines_run_reads_an_item_a_wake_up_is_working_without_waiting(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = connected(rpc, browser, fake_google, fake_openai)
    routine = a_routine(rpc)
    dana = Hold()
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(ORDER_FORM)), when=about(DANA))
    fake_openai.reply(dana, "Dana's email is read.", when=about(DANA))
    arrives(fake_google, clock, account, "dana-thread", DANA)
    dana.wait_reached()
    try:
        item = only_open_item()
        fake_openai.reply(
            ToolCall("UpdateOpenItems", {"action": "read", "id": item}, call_id="read"),
            when=the_routines_run,
        )
        fake_openai.reply("One deal is waiting on you.", when=the_routines_run)
        rpc.call("routine.run", {"routine_id": routine})
        read = output_of(fake_openai, "read")
        assert "other work of Atlas" not in json.dumps(read), read
        assert until(lambda: len(its_requests(fake_openai)) == 2)
    finally:
        dana.release()
