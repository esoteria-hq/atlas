"""Forget everything over /ws leaves nothing of what Atlas's own runs read and saved: first
discovery's look at the user's recent mail, a routine's run and a round each read an email, saved
a heard line and left a Rolodex note, and the round its round note. Afterwards no table holds
those words, while the routine still runs and its card is still there (.scratch/atlas-memory/
spec.md, Remove and Forget; issue 17)."""

import time
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.api import first_discovery
from atlas.connections.reach import Using
from atlas.harness.agent import Agent
from atlas.store import first_discovery as discovery_store
from atlas.store import heartbeat_file
from atlas.store.db import connect
from tests.api.atlas_card_results import settled
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.table_scan import rows_holding
from tests.fakes.clock import MovableClock
from tests.fakes.discovery_scripts import script_discovery
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent
from tests.fakes.google_data import Mail
from tests.waits import HANG_GUARD

ROUNDS = "# Doing rounds"

# What Sarah's email asked, and what first discovery heard and noted from it.
SARAH_ASKED = "Please send the Northwind order form by Friday"
DISCOVERY_HEARD = "Owns the Northwind renewal."
SARAH = "Sarah Kim now runs procurement at Northwind"
# What Dana's email said, which the routine's run read, heard and noted.
ROUTINE_HEARD = "Promoted to VP of Sales."
SAM = "Sam Lee is now CEO of Acme"
# What Lee's email said, which the round read, heard, noted and left for the next round.
ROUND_HEARD = "Moved to the Pune office."
PRIYA = "Priya Rao joined Globex as CFO"
ROUND_NOTE = "Went over Gmail; Priya at Globex wants the security review next week."

EVERY_WORD = (
    SARAH_ASKED,
    DISCOVERY_HEARD,
    SARAH,
    ROUTINE_HEARD,
    SAM,
    ROUND_HEARD,
    PRIYA,
    ROUND_NOTE,
)

# How long after its first look first discovery takes its next: longer than the routine's run
# and the round take, as on CI's faster runners (2026-11-08), so the next look comes after them.
NEXT_LOOK_AFTER = 3.0


@pytest.fixture(autouse=True)
def late_next_look(monkeypatch: pytest.MonkeyPatch) -> None:
    """First discovery looks at Sarah's thread twice, as a thread may hold more than one finding;
    its next look comes `NEXT_LOOK_AFTER` seconds after its first, not at its next half-second
    pass, so the test can't pass by the next look happening to come early."""
    collect = first_discovery.collect
    first_look: list[float] = []

    async def later(agent: Agent, using: Using) -> None:
        if first_look and time.monotonic() < first_look[0] + NEXT_LOOK_AFTER:
            return
        await collect(agent, using)
        if not first_look and discovery_store.batches(using.database):
            first_look.append(time.monotonic())

    monkeypatch.setattr(first_discovery, "collect", later)


@pytest.fixture
def clock() -> MovableClock:
    # Night in UTC, so no round runs before the test moves the clock into the day.
    return MovableClock(datetime(2026, 10, 9, 3, 0, tzinfo=UTC))


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {
        "observe_sources": True,
        "discover_mail": True,
        "own_work": {"rounds", "tidy_up"},
        "run_briefs": False,
    }


def _heard(content: str, words: str) -> ToolCall:
    """A save the run's memory holds as heard, resting on the sender's `words`."""
    return ToolCall(
        "UpdateMemory",
        {"action": "write", "section": "Notes", "fact": content, "words": words},
    )


def _note(page: str, claim: str, sender: str) -> ToolCall:
    return ToolCall(
        "LeaveRolodexNote",
        {
            "about": page,
            "kind": "person",
            "claim": claim,
            "words": claim + ".",
            "source": f"email from {sender}",
        },
    )


def _read(thread: str) -> ToolCall:
    return ToolCall("ReadEmailThread", {"account": "rep@acme.com", "thread_id": thread})


def _in_the_routines_run(body: dict[str, Any]) -> bool:
    return "This run of Weekly news" in str(body.get("input"))


def _in_a_round(body: dict[str, Any]) -> bool:
    return ROUNDS in str(prompt_sent(body))


def _mail(google: FakeGoogle, clock: MovableClock) -> None:
    """Sarah's email lies in first discovery's 30 days; Dana's and Lee's are older, so only the
    routine's run and the round read them."""
    now = clock().timestamp()
    box = google.mailbox("rep@acme.com")
    box.add(
        Mail(
            "order-form",
            sender="Sarah Kim <sarah@northwind.com>",
            to="rep@acme.com",
            subject="Order form",
            text=f"{SARAH_ASKED}. {SARAH}, so it comes to me now.",
            received=int((now - 4 * 86400) * 1000),
        )
    )
    for thread, sender, text in (
        ("promotion", "Dana <dana@globex.com>", f"Congrats on the promotion! Also: {SAM}."),
        ("globex", "Lee <lee@globex.com>", f"News: {PRIYA}. She wants the security review."),
    ):
        box.add(
            Mail(
                thread,
                sender=sender,
                to="rep@acme.com",
                subject="News",
                text=text,
                received=int((now - 60 * 86400) * 1000),
            )
        )


def _settled(rpc: Rpc) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while any(t["status"] in {"ready", "running"} for t in rpc.call("task.list")["tasks"]):
        assert time.monotonic() < deadline, rpc.call("task.list")
        time.sleep(0.05)


def _discovery_finished(rpc: Rpc) -> None:
    """Wait until first discovery has read all it will: every mailbox's 30 days covered and
    nothing at work."""
    deadline = time.monotonic() + HANG_GUARD
    while not (accounts := rpc.call("discovery.status")["accounts"]) or not all(
        a["complete"] for a in accounts
    ):
        assert time.monotonic() < deadline, rpc.call("discovery.status")
        time.sleep(0.05)
    _settled(rpc)


def _first_discovery(rpc: Rpc, browser: TestClient, google: FakeGoogle, model: FakeOpenAI) -> None:
    """Connecting the mailbox starts first discovery, which brings Sarah's ask as a card,
    hears and notes what her email said, and finishes."""
    model.fallback_reply(
        "No further independent supported finding remains.",
        when=lambda body: any(t["name"] == "PublishFirstDiscovery" for t in body.get("tools", [])),
    )
    script_discovery(
        model,
        ToolCall(
            "PublishFirstDiscovery",
            {
                "title": "Sarah is waiting for the order form",
                "text": "Sarah asked for the Northwind order form by Friday.",
                "category": "grow",
                "reason": "A buyer is waiting to order.",
                "kind": "request",
                "thread_id": "order-form",
                "message_id": "order-form-1",
                "quote": SARAH_ASKED,
                "urgent": False,
            },
        ),
        _heard(DISCOVERY_HEARD, "so it comes to me now"),
        _note("people/sarah-kim.md", SARAH, "sarah@northwind.com"),
    )
    connect_google(rpc, browser, google, "rep@acme.com")
    # A card and nothing running don't mean it's done: its next look at the thread may be due.
    _discovery_finished(rpc)


def _routine_run(rpc: Rpc, model: FakeOpenAI) -> tuple[str, str]:
    """A weekly routine's run reads Dana's email, hears and notes what it said and brings a card;
    the routine's id and the card's."""
    routine = rpc.call(
        "routine.save",
        {
            "name": "Weekly news",
            "instruction": "Look over the week's news from customers",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
        },
    )["routine"]["id"]
    model.reply(_read("promotion"), when=_in_the_routines_run)
    model.reply(
        _heard(ROUTINE_HEARD, "Congrats on the promotion"),
        _note("people/sam-lee.md", SAM, "dana@globex.com"),
        when=_in_the_routines_run,
    )
    model.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Acme has a new CEO",
                "text": "Acme's leadership changed this week; worth a congratulations.",
                "category": "grow",
                "reason": "A new CEO reviews vendors.",
            },
        ),
        when=_in_the_routines_run,
    )
    task_id = str(rpc.call("routine.run", {"routine_id": routine})["task_id"])
    settled(rpc, task_id)
    _settled(rpc)
    return str(routine), task_id


def _a_round(rpc: Rpc, model: FakeOpenAI, clock: MovableClock) -> None:
    """The day's first round reads Lee's email, hears and notes what it said and leaves its note."""
    model.reply(_read("globex"), when=_in_a_round)
    model.reply(
        _heard(ROUND_HEARD, "She wants the security review"),
        _note("people/priya-rao.md", PRIYA, "lee@globex.com"),
        when=_in_a_round,
    )
    model.reply(ToolCall("WriteRoundNote", {"note": ROUND_NOTE}), when=_in_a_round)
    heartbeat_file.add("Read the Globex thread for news that needs attention.")
    clock.now = datetime(2026, 10, 9, 9, 0, tzinfo=UTC)
    deadline = time.monotonic() + HANG_GUARD
    while sum(map(_in_a_round, model.requests)) < 3:
        assert time.monotonic() < deadline, rpc.call("task.list")
        time.sleep(0.05)
    _settled(rpc)


def _holding() -> dict[str, dict[str, int]]:
    with closing(connect()) as database:
        return {words: rows_holding(database, words) for words in EVERY_WORD}


def test_forget_everything_leaves_no_word_rounds_first_discovery_or_routine_runs_saw_or_saved(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    config.save_rep_timezone("UTC")
    _mail(fake_google, clock)
    _first_discovery(rpc, browser, fake_google, fake_openai)
    routine, card = _routine_run(rpc, fake_openai)
    _a_round(rpc, fake_openai, clock)
    before = _holding()
    # Each run read, heard and noted its words; the round left its note.
    assert all(before.values()), before

    rpc.call("rep.forget")

    # Nothing brings them back: first discovery, done reading, doesn't read that mail again.
    _discovery_finished(rpc)
    assert _holding() == {words: {} for words in EVERY_WORD}
    # First discovery doesn't run again, and Home announces no card that went with its session.
    status = rpc.call("discovery.status")
    assert status["state"] == "ready"
    assert [(f["quote"], bool(f["seen_at"])) for f in status["findings"]] == [("", True)]
    # The routine's card is kept and the routine runs again.
    assert rpc.call("execution.get", {"task_id": card})["card"]["title"] == "Acme has a new CEO"
    fake_openai.reply(
        "Nothing new this week.",
        when=_in_the_routines_run,
    )
    again = str(rpc.call("routine.run", {"routine_id": routine})["task_id"])
    assert settled(rpc, again)["task"]["status"] == "completed"
