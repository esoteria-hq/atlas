"""Forget everything over /ws leaves nothing of what Atlas's own runs read and saved."""

import threading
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

SARAH_ASKED = "Please send the Northwind order form by Friday"
DISCOVERY_HEARD = "Owns the Northwind renewal."
SARAH = "Sarah Kim now runs procurement at Northwind"
ROUTINE_HEARD = "Promoted to VP of Sales."
SAM = "Sam Lee is now CEO of Acme"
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


@pytest.fixture
def next_look(monkeypatch: pytest.MonkeyPatch) -> threading.Event:
    """First discovery's next look at Sarah's thread waits for this, after its first."""
    collect = first_discovery.collect
    looked = threading.Event()
    let_go = threading.Event()

    async def later(agent: Agent, using: Using) -> None:
        if looked.is_set() and not let_go.is_set():
            return
        await collect(agent, using)
        if discovery_store.batches(using.database):
            looked.set()

    monkeypatch.setattr(first_discovery, "collect", later)
    return let_go


@pytest.fixture
def clock() -> MovableClock:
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
    deadline = time.monotonic() + HANG_GUARD
    while not (accounts := rpc.call("discovery.status")["accounts"]) or not all(
        a["complete"] for a in accounts
    ):
        assert time.monotonic() < deadline, rpc.call("discovery.status")
        time.sleep(0.05)
    _settled(rpc)


def _first_discovery(rpc: Rpc, browser: TestClient, google: FakeGoogle, model: FakeOpenAI) -> None:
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


def _routine_run(rpc: Rpc, model: FakeOpenAI) -> tuple[str, str]:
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
    next_look: threading.Event,
) -> None:
    config.save_rep_timezone("UTC")
    _mail(fake_google, clock)
    _first_discovery(rpc, browser, fake_google, fake_openai)
    routine, card = _routine_run(rpc, fake_openai)
    _a_round(rpc, fake_openai, clock)
    next_look.set()
    _discovery_finished(rpc)
    before = _holding()
    assert all(before.values()), before

    rpc.call("rep.forget")

    _discovery_finished(rpc)
    assert _holding() == {words: {} for words in EVERY_WORD}
    status = rpc.call("discovery.status")
    assert status["state"] == "ready"
    assert [(f["quote"], bool(f["seen_at"])) for f in status["findings"]] == [("", True)]
    assert rpc.call("execution.get", {"task_id": card})["card"]["title"] == "Acme has a new CEO"
    fake_openai.reply(
        "Nothing new this week.",
        when=_in_the_routines_run,
    )
    again = str(rpc.call("routine.run", {"routine_id": routine})["task_id"])
    assert settled(rpc, again)["task"]["status"] == "completed"
