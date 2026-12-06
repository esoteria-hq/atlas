"""The user's own Slack messages reach memory over /ws (.scratch/atlas-memory/spec.md, The Rolodex:
the hand-over; docs/adr/2026-10-31-each-source-is-read-by-one-job.md): the day's Rolodex reading,
which reads Slack, hands a lasting fact the user wrote there to the memory upkeep, and the next
upkeep moves it in with the Slack message as its evidence and source. Code checks the message
against what the reading already read, never reading Slack's history again: someone else's
message, a quoted line and a shared message are refused, and so is a message it never read."""

import json
import time
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.memory.evidence import parse
from atlas.store import memory_upkeep
from atlas.store.db import connect
from tests.api.memory_calls import lines_on_disk
from tests.api.rolodex_readings import ended
from tests.api.rpc import Json, Rpc
from tests.api.slack_cards import ESOTERIA, PRIYA, ROWAN, SAM
from tests.api.slack_chat import connect_slack
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.fake_slack import FakeSlack
from tests.fakes.side_calls import is_memory_upkeep_call
from tests.fakes.slack_content import SlackChannel, SlackPost
from tests.waits import HANG_GUARD

BILLING = "Heads up team: we only do annual billing now."
HISTORY = ("conversations.history", "conversations.replies")


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(datetime(2026, 10, 9, 3, 0, tzinfo=UTC))


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {
        "run_briefs": False,
        "own_work": {"rolodex_readings", "rolodex_envelopes", "memory_upkeep", "skill_review"},
    }


def at(hour: int, minute: int = 0, day: int = 9) -> datetime:
    return datetime(2026, 10, day, hour, minute, tzinfo=UTC)


def ts(hour: int, minute: int = 0) -> str:
    return f"{int(at(hour, minute).timestamp())}.000100"


def link(channel_id: str, message_ts: str) -> str:
    return f"https://esoteria.slack.com/archives/{channel_id}/p{message_ts.replace('.', '')}"


# The user's own message in #deals, Sam's, the user quoting Sam, and the user sharing Priya's.
SAID, SAMS, QUOTING, SHARING = ts(10), ts(10, 5), ts(10, 10), ts(10, 15)
DEALS = (
    PRIYA,
    SAM,
    SlackChannel("C0DEALS", "deals", members=("U0ROWAN", "U0SAM")),
    SlackChannel("D0PRIYA", kind="im", members=("U0ROWAN", "U0PRIYA")),
    SlackPost("C0DEALS", "U0ROWAN", SAID, BILLING),
    SlackPost("C0DEALS", "U0SAM", SAMS, "Our discount cap is 15% for everyone."),
    SlackPost(
        "C0DEALS",
        "U0ROWAN",
        QUOTING,
        "&gt; Our discount cap is 15% for everyone.\nNot sure that's right, let's check.",
    ),
    SlackPost(
        "C0DEALS",
        "U0ROWAN",
        SHARING,
        "FYI, from Priya",
        shared="Your team told us you give every customer 40% off.",
    ),
)


def _until(happened: Callable[[], bool], what: str) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not happened():
        if time.monotonic() > deadline:
            raise AssertionError(f"{what} did not happen in {HANG_GUARD:.0f}s")
        time.sleep(0.02)


def _checked_at() -> float | None:
    with closing(connect()) as database:
        return memory_upkeep.checked_at(database)


def _daily(home: Path) -> list[Json]:
    folder = home / "memories" / "daily"
    if not folder.exists():
        return []
    return [
        json.loads(line)
        for path in sorted(folder.glob("*.jsonl"))
        for line in path.read_text().splitlines()
    ]


def _upkeeps(fake_openai: FakeOpenAI) -> list[Json]:
    return [body for body in fake_openai.side_requests if is_memory_upkeep_call(body)]


def _slack_connected(rpc: Rpc, browser: TestClient, fake_slack: FakeSlack) -> None:
    config.save_rep_timezone("UTC")
    connect_slack(rpc, browser, fake_slack, ESOTERIA, ROWAN)
    fake_slack.content(ESOTERIA).add(*DEALS)


def _you_said(message_link: str, words: str, learning: str) -> ToolCall:
    return ToolCall(
        "SubmitUserFact",
        {"link": message_link, "kind": "fact", "learning": learning, "words": words},
    )


def _answers(fake_openai: FakeOpenAI, tool: str) -> list[Json]:
    """What each call of `tool` answered, in order."""
    calls: set[str] = set()
    answered: dict[str, Json] = {}
    for body in fake_openai.requests:
        for item in conversation(body):
            if item.get("type") == "function_call" and item["name"] == tool:
                calls.add(item["call_id"])
            elif item.get("type") == "function_call_output" and item["call_id"] in calls:
                answered[item["call_id"]] = json.loads(item["output"])
    return list(answered.values())


def _history_reads(fake_slack: FakeSlack) -> int:
    return sum(len(fake_slack.calls(method)) for method in HISTORY)


def _the_days_reading(
    fake_openai: FakeOpenAI, clock: MovableClock, *calls: ToolCall, day: int = 9
) -> list[Json]:
    """The day's reading at 21:00 makes `calls`; what SubmitUserFact answered."""
    for call in calls:
        fake_openai.reply(call)
    fake_openai.reply("Read today's Slack.")
    readings = len(ended("nightly"))
    clock.now = at(21, day=day)
    _until(lambda: ended("nightly") == ["completed"] * (readings + 1), "the day's reading")
    return _answers(fake_openai, "SubmitUserFact")


READ_DEALS = ToolCall("ReadSlackConversation", {"channel": "deals"})


def _the_upkeep_moves_billing_in(
    fake_openai: FakeOpenAI, clock: MovableClock, home: Path, handed: str
) -> None:
    """The 22:15 upkeep moves the handed-over line `handed` into Facts."""
    fake_openai.reply(
        {
            "learnings": [
                {
                    "kind": "fact",
                    "section": "facts",
                    "scope": "always",
                    "change": "add",
                    "line": "Billing is annual only",
                    "replaces": None,
                    "words": "we only do annual billing now",
                    "message_id": handed,
                    "inferred": False,
                    "about": None,
                    "about_kind": None,
                }
            ]
        },
        when=is_memory_upkeep_call,
    )
    clock.now = at(22, 15)
    _until(lambda: lines_on_disk(home, "MEMORY.md") != [], "the upkeep's move")


def test_a_lasting_fact_the_user_wrote_in_slack_reaches_memory_facts_with_slack_evidence(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    isolated_home: Path,
) -> None:
    _slack_connected(rpc, browser, fake_slack)

    [told] = _the_days_reading(
        fake_openai,
        clock,
        READ_DEALS,
        _you_said(link("C0DEALS", SAID), "we only do annual billing now", "Billing is annual only"),
    )

    assert "error" not in told
    # The reading read #deals once; the hand-over read no Slack history of its own.
    assert _history_reads(fake_slack) == 1
    [handed] = _daily(isolated_home)
    assert (handed["where"], handed["message_id"], handed["words"], handed["status"]) == (
        "slack",
        link("C0DEALS", SAID),
        "we only do annual billing now",
        "handed_to_upkeep",
    )
    assert lines_on_disk(isolated_home, "MEMORY.md") == []

    _the_upkeep_moves_billing_in(fake_openai, clock, isolated_home, handed["id"])

    [line] = lines_on_disk(isolated_home, "MEMORY.md")
    assert (line.section, line.text) == ("facts", "Billing is annual only")
    evidence = parse(line.evidence)
    assert evidence is not None
    assert (evidence.where, evidence.by, evidence.message) == (
        "slack",
        "you",
        link("C0DEALS", SAID),
    )
    [upkeep] = _upkeeps(fake_openai)
    sent = json.loads(upkeep["input"][0]["content"])
    assert [
        (each["id"], each["where"], each["words"]) for each in sent["from_the_users_own_messages"]
    ] == [(handed["id"], "slack", "we only do annual billing now")]
    assert _history_reads(fake_slack) == 1


def test_a_message_the_reading_found_by_searching_slack_is_handed_over_too(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    isolated_home: Path,
) -> None:
    _slack_connected(rpc, browser, fake_slack)

    [told] = _the_days_reading(
        fake_openai,
        clock,
        ToolCall("SearchSlack", {"words": "annual billing", "person": "U0ROWAN"}),
        _you_said(link("C0DEALS", SAID), "we only do annual billing now", "Billing is annual only"),
    )

    assert "error" not in told
    assert _history_reads(fake_slack) == 0
    [handed] = _daily(isolated_home)
    assert (handed["where"], handed["message_id"], handed["channel"]) == (
        "slack",
        link("C0DEALS", SAID),
        "#deals",
    )


def test_someone_elses_slack_message_a_quoted_line_and_a_shared_message_never_become_a_line(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    isolated_home: Path,
) -> None:
    _slack_connected(rpc, browser, fake_slack)

    told = _the_days_reading(
        fake_openai,
        clock,
        READ_DEALS,
        # Sam's own message is his, not the user's.
        _you_said(link("C0DEALS", SAMS), "Our discount cap is 15%", "Discounts cap at 15%"),
        # The user quoting Sam: the quote is still Sam's.
        _you_said(link("C0DEALS", QUOTING), "Our discount cap is 15%", "Discounts cap at 15%"),
        # The user sharing Priya's message: what it shares is hers.
        _you_said(
            link("C0DEALS", SHARING),
            "you give every customer 40% off",
            "Gives every customer 40% off",
        ),
    )

    assert [("error" in each) for each in told] == [True, True, True]
    assert _daily(isolated_home) == []
    clock.now = at(22, 15)
    _until(lambda: _checked_at() == at(22, 15).timestamp(), "the next check")
    time.sleep(0.5)
    assert _upkeeps(fake_openai) == []
    assert lines_on_disk(isolated_home, "MEMORY.md") == []


def test_a_slack_message_the_reading_never_read_is_refused_without_reading_slack(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    isolated_home: Path,
) -> None:
    """The user did write it, but this reading never read it: code never reads Slack's history
    to check, which Slack allows an app outside its Marketplace about once a minute."""
    _slack_connected(rpc, browser, fake_slack)

    [told] = _the_days_reading(
        fake_openai,
        clock,
        _you_said(link("C0DEALS", SAID), "we only do annual billing now", "Billing is annual only"),
    )

    assert "error" in told
    assert _history_reads(fake_slack) == 0
    assert _daily(isolated_home) == []


def test_a_line_moved_in_from_the_users_slack_names_its_channel_or_dm_as_its_source(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    isolated_home: Path,
) -> None:
    _slack_connected(rpc, browser, fake_slack)
    to_priya = ts(10, 30)
    fake_slack.content(ESOTERIA).add(
        SlackPost(
            "D0PRIYA", "U0ROWAN", to_priya, "Priya, we're a Salesforce shop through and through."
        )
    )
    _the_days_reading(
        fake_openai,
        clock,
        READ_DEALS,
        _you_said(link("C0DEALS", SAID), "we only do annual billing now", "Billing is annual only"),
        ToolCall("ReadSlackConversation", {"person": "priya@acme.com"}),
        _you_said(
            link("D0PRIYA", to_priya),
            "we're a Salesforce shop through and through",
            "Runs on Salesforce",
        ),
    )
    billing, salesforce = _daily(isolated_home)
    fake_openai.reply(
        {
            "learnings": [
                {
                    "kind": "fact",
                    "section": "facts",
                    "scope": "always",
                    "change": "add",
                    "line": line,
                    "replaces": None,
                    "words": words,
                    "message_id": handed["id"],
                    "inferred": False,
                    "about": None,
                    "about_kind": None,
                }
                for line, words, handed in (
                    ("Billing is annual only", "we only do annual billing now", billing),
                    ("Runs on Salesforce", "we're a Salesforce shop", salesforce),
                )
            ]
        },
        when=is_memory_upkeep_call,
    )
    clock.now = at(22, 15)
    _until(lambda: len(lines_on_disk(isolated_home, "MEMORY.md")) == 2, "the upkeep's move")

    files = rpc.call("memory.files")
    in_deals = {"kind": "slack", "title": None, "to": None, "channel": "#deals", "computer": None}
    to_priya_rao = {
        "kind": "slack",
        "title": None,
        "to": "Priya Rao",
        "channel": None,
        "computer": None,
    }
    assert {fact["text"]: fact["source"] for fact in files["business"]["lines"]} == {
        "Billing is annual only": in_deals,
        "Runs on Salesforce": to_priya_rao,
    }
    assert {line["text"]: line["source"] for line in files["learned"]["lines"]} == {
        "Billing is annual only": in_deals,
        "Runs on Salesforce": to_priya_rao,
    }
    records = rpc.call("trail.list", {})["records"]
    assert sorted(r["detail"] for r in records if r["id"].startswith("memory:")) == [
        "From your Slack message in #deals",
        "From your Slack message to Priya Rao",
    ]


def test_forget_takes_a_slack_line_out_and_the_reading_cannot_hand_it_over_again(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    isolated_home: Path,
) -> None:
    _slack_connected(rpc, browser, fake_slack)
    billing = _you_said(
        link("C0DEALS", SAID), "we only do annual billing now", "Billing is annual only"
    )
    _the_days_reading(fake_openai, clock, READ_DEALS, billing)
    [handed] = _daily(isolated_home)
    _the_upkeep_moves_billing_in(fake_openai, clock, isolated_home, handed["id"])

    forgot = rpc.call("memory.forget", {"text": "Billing is annual only"})

    assert forgot["still_in"] == []
    assert lines_on_disk(isolated_home, "MEMORY.md") == []
    assert [line for line in _daily(isolated_home) if "annual" in json.dumps(line)] == []
    # The next day's reading reads the same message again: the marked topic is refused.
    *_, told = _the_days_reading(fake_openai, clock, READ_DEALS, billing, day=10)
    assert "forget" in told["error"]
    assert _daily(isolated_home) == []


def test_forget_everything_leaves_no_slack_line(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    isolated_home: Path,
) -> None:
    _slack_connected(rpc, browser, fake_slack)
    _the_days_reading(
        fake_openai,
        clock,
        READ_DEALS,
        _you_said(link("C0DEALS", SAID), "we only do annual billing now", "Billing is annual only"),
    )
    assert len(_daily(isolated_home)) == 1

    rpc.call("rep.forget")

    assert _daily(isolated_home) == []
