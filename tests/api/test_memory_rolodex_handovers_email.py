"""A lasting fact the user wrote in their own email reaches memory (.scratch/atlas-memory/spec.md,
The Rolodex and Memory upkeep): the reading writes it as a "you said" line and the next upkeep moves
it into memory's facts within two hours, naming that email as its source; a chat correction made
later the same day still wins, and the upkeep is shown the archived line the email is about."""

import json
import time
from pathlib import Path

from fastapi.testclient import TestClient

from atlas.memory import archive
from atlas.memory.archive import Archived
from atlas.memory.evidence import parse
from atlas.memory.layout import Line
from atlas.store import rolodex_notes
from atlas.store.db import connect
from atlas.store.rolodex_pages import read
from tests.api.memory_calls import lines_on_disk
from tests.api.memory_handover_cases import (
    PRICING,
    QUOTED_REPLY,
    at,
    checked_at,
    daily,
    mail_connected,
    priya_and_the_users_reply,
    read_by_the_hourly_reading,
    the_upkeep_moves_pricing_in,
    until,
    upkeeps,
    you_said,
)
from tests.api.memory_handover_cases import app_options as app_options
from tests.api.memory_handover_cases import clock as clock
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.side_calls import is_memory_upkeep_call


def test_a_lasting_fact_in_the_users_own_email_reaches_memory_facts_within_two_hours(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    isolated_home: Path,
) -> None:
    mail_connected(rpc, browser, fake_google)
    priya_and_the_users_reply(fake_google, QUOTED_REPLY)

    [told] = read_by_the_hourly_reading(
        fake_openai,
        clock,
        you_said("our pricing is now $50 a seat", "Pricing is $50 a seat"),
    )

    assert "error" not in told
    [handed] = daily(isolated_home)
    assert (handed["where"], handed["message_id"], handed["words"]) == (
        "email",
        "t-pricing-2",
        "our pricing is now $50 a seat",
    )
    # The reading never writes the files themselves.
    assert lines_on_disk(isolated_home, "MEMORY.md") == []

    the_upkeep_moves_pricing_in(fake_openai, clock, isolated_home, handed["id"])

    [line] = lines_on_disk(isolated_home, "MEMORY.md")
    assert (line.section, line.text) == ("facts", "Pricing is $50 a seat")
    evidence = parse(line.evidence)
    assert evidence is not None
    assert (evidence.where, evidence.by, evidence.message) == ("email", "you", "t-pricing-2")
    [upkeep] = upkeeps(fake_openai)
    sent = json.loads(upkeep["input"][0]["content"])
    assert [
        (each["id"], each["where"], each["words"]) for each in sent["from_the_users_own_messages"]
    ] == [(handed["id"], "email", "our pricing is now $50 a seat")]
    # Moved in once: the next hour has nothing new and makes no call.
    clock.now = at(13, 30)
    until(lambda: checked_at() == at(13, 30).timestamp(), "the next check")
    time.sleep(0.5)
    assert len(upkeeps(fake_openai)) == 1
    assert read("people/priya-shah.md") is None
    assert rolodex_notes.pending(connect()) == []


def test_a_line_moved_in_from_the_users_email_names_that_email_as_its_source(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    isolated_home: Path,
) -> None:
    """What Atlas knows shows where the line came from: the user's email, whom it went to and
    its subject, in Facts and in Recently learned, and What Atlas did names it too; never no
    source, nor a conversation."""
    mail_connected(rpc, browser, fake_google)
    priya_and_the_users_reply(fake_google, PRICING)
    read_by_the_hourly_reading(
        fake_openai,
        clock,
        you_said("our pricing is now $50 a seat", "Pricing is $50 a seat"),
    )
    [handed] = daily(isolated_home)
    the_upkeep_moves_pricing_in(fake_openai, clock, isolated_home, handed["id"])

    files = rpc.call("memory.files")
    the_users_email = {
        "kind": "email",
        "title": "Re: Pricing",
        "to": "Priya Shah",
        "channel": None,
        "computer": None,
    }
    [fact] = files["business"]["lines"]
    assert (fact["text"], fact["source"]) == ("Pricing is $50 a seat", the_users_email)
    [learned] = files["learned"]["lines"]
    assert (learned["text"], learned["source"], learned["reader"], learned["said"]) == (
        "Pricing is $50 a seat",
        the_users_email,
        None,
        "our pricing is now $50 a seat",
    )
    # What Atlas did names it too.
    records = rpc.call("trail.list", {})["records"]
    [moved_in] = [r for r in records if r["id"].startswith("memory:")]
    assert moved_in["detail"] == "From your email to Priya Shah"


def test_a_chat_correction_survives_the_users_earlier_email_that_day_handed_over_later(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    isolated_home: Path,
) -> None:
    """The user wrote $50 a seat in an email at 10:15 and corrected it to $60 in chat at 11:00;
    the email reaches the upkeep at 12:15 and changes nothing, its words kept in the daily file."""
    mail_connected(rpc, browser, fake_google)
    priya_and_the_users_reply(fake_google, PRICING)
    read_by_the_hourly_reading(
        fake_openai,
        clock,
        you_said("our pricing is now $50 a seat", "Pricing is $50 a seat"),
    )
    [handed] = daily(isolated_home)
    fake_openai.reply(
        ToolCall(
            "UpdateMemory", {"action": "write", "section": "Facts", "fact": "Pricing is $60 a seat"}
        )
    )
    fake_openai.reply("Saved: $60 a seat.")
    rpc.submit(rpc.call("session.create")["session_id"], "Correction: pricing is $60 a seat now")
    fake_openai.reply(
        {
            "learnings": [
                {
                    "kind": "fact",
                    "section": "facts",
                    "scope": "always",
                    "change": "update",
                    "line": "Pricing is $50 a seat",
                    "replaces": "Pricing is $60 a seat",
                    "words": "our pricing is now $50 a seat",
                    "message_id": handed["id"],
                    "inferred": False,
                    "about": None,
                    "about_kind": None,
                }
            ]
        },
        when=is_memory_upkeep_call,
    )

    clock.now = at(12, 15)
    until(
        lambda: (
            [d["status"] for d in daily(isolated_home) if d["id"] == handed["id"]]
            == ["taken_by_upkeep"]
        ),
        "the upkeep's pass",
    )

    assert [line.text for line in lines_on_disk(isolated_home, "MEMORY.md")] == [
        "Pricing is $60 a seat"
    ]
    assert [d["words"] for d in daily(isolated_home) if d["learning"] == "Pricing is $50 a seat"][
        -1
    ] == "our pricing is now $50 a seat"


def test_the_upkeep_is_shown_the_archived_line_the_users_email_is_about(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    """A fact moved out to Archived memory and then written in the user's own email is updated
    back, not added twice: the upkeep is shown that archived line even with no chat to match."""
    mail_connected(rpc, browser, fake_google)
    archive.keep([Archived(Line("facts", "Pricing is $40 a seat"), 0, at(3).timestamp())])
    priya_and_the_users_reply(fake_google, PRICING)
    read_by_the_hourly_reading(
        fake_openai,
        clock,
        you_said("our pricing is now $50 a seat", "Pricing is $50 a seat"),
    )

    fake_openai.reply({"learnings": []}, when=is_memory_upkeep_call)
    clock.now = at(12, 15)
    until(lambda: upkeeps(fake_openai) != [], "the upkeep's call")

    [upkeep] = upkeeps(fake_openai)
    sent = json.loads(upkeep["input"][0]["content"])
    assert sent["messages"] == []
    assert [shown["line"] for shown in sent["Archived memory"]] == ["Pricing is $40 a seat"]
