"""A chat answers "what did you send?" from What Atlas did: ReadTrail reads the Trail's records
for a period, with what went, to whom and on whose say-so (D1, trace 44573907…: the chat said
nothing went out this month while What Atlas did listed three)."""

import json
import time
from contextlib import closing
from typing import Any

from atlas.store.db import connect
from tests.api import trail_records as seed
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation

HOUR = 3600.0
DAY = 86400.0
EMAIL = {
    "to": ["priya@acme.com"],
    "cc": [],
    "bcc": [],
    "subject": "Pilot terms",
    "body": "Hi Priya, the pilot terms are attached.",
    "thread_id": None,
    "attachments": [],
}


def _read(fake_openai: FakeOpenAI, rpc: Rpc, arguments: dict[str, Any]) -> dict[str, Any]:
    called = {"namespace": "atlas", "toolName": "ReadTrail", "arguments": arguments}
    fake_openai.reply(ToolCall("CallDynamicTool", called, call_id="trail"))
    fake_openai.reply("Two emails went out.")
    rpc.submit(rpc.call("session.create")["session_id"], "Which emails went out this month?")
    [result] = [
        item
        for item in conversation(fake_openai.requests[-1])
        if item.get("type") == "function_call_output" and item["call_id"] == "trail"
    ]
    return json.loads(result["output"])


def test_the_chat_reads_what_went_out_with_whose_say_so(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    # The engine's clock, not the wall's: ReadTrail's period runs back from the engine's today.
    now = clock.now.timestamp()
    with closing(connect()) as database:
        session = seed.chat(database, "Acme pilot", now=now - HOUR)
        seed.on_the_rolodex("Priya Shah", "priya@acme.com")
        seed.decided(database, session, "email.send", EMAIL, now=now - HOUR)
        seed.decided(database, session, "email.send", EMAIL, now=now - 45 * DAY)
        seed.decided(database, session, "email.send", EMAIL, now=now - HOUR, status="dismissed")

    went_out = _read(fake_openai, rpc, {"went_out": True})

    # The default period is the last 30 days: the email from 45 days ago is left out, and the one
    # the user discarded never went.
    [email] = went_out["records"]
    assert went_out["count"] == 1
    assert email["what"] == "Emailed Priya Shah: Pilot terms"
    assert email["went_out"] is True
    assert email["say_so"] == "the user's yes on its card"
    assert email["to"] == ["Priya Shah"]
    assert email["subject"] == "Pilot terms"


def test_a_period_is_read_by_its_days(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    now = clock.now.timestamp()
    with closing(connect()) as database:
        session = seed.chat(database, "Acme pilot", now=now - HOUR)
        seed.decided(database, session, "email.send", EMAIL, now=now - 45 * DAY)

    old = time.strftime("%Y-%m-%d", time.gmtime(now - 50 * DAY))
    found = _read(fake_openai, rpc, {"since": old, "went_out": True})

    assert found["count"] == 1
    assert found["from"] == old


def test_a_day_written_wrong_is_refused(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    assert "YYYY-MM-DD" in _read(fake_openai, rpc, {"since": "last month"})["error"]
