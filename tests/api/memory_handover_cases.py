"""What the memory and Rolodex hand-over tests share
(tests/api/test_memory_rolodex_handovers_*.py)."""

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
from atlas.store import memory_upkeep
from atlas.store.db import connect
from tests.api.google_accounts import connect_google
from tests.api.loop_passes import Passes, envelope_passes
from tests.api.memory_calls import lines_on_disk
from tests.api.rolodex_readings import ended, looked, to_read
from tests.api.rpc import Json, Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.google_data import Mail
from tests.fakes.side_calls import is_memory_upkeep_call
from tests.waits import HANG_GUARD

USER = "dana@example.com"
PRICING = "Hi Priya, our pricing is now $50 a seat. Happy to walk you through it."
QUOTED_REPLY = (
    f"{PRICING}\n\nOn Thu, Oct 9, 2026 at 10:00 AM Priya Shah <priya@northwind.com> wrote:\n"
    "> Our budget is $30 a seat and we always sign annual contracts.\n"
)


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(datetime(2026, 10, 9, 3, 0, tzinfo=UTC))


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {
        "run_briefs": False,
        "own_work": {"rolodex_readings", "rolodex_envelopes", "memory_upkeep", "skill_review"},
    }


@pytest.fixture
def envelopes(monkeypatch: pytest.MonkeyPatch) -> Passes:
    return envelope_passes(monkeypatch)


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, 9, hour, minute, tzinfo=UTC)


def until(happened: Callable[[], bool], what: str) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not happened():
        if time.monotonic() > deadline:
            raise AssertionError(f"{what} did not happen in {HANG_GUARD:.0f}s")
        time.sleep(0.02)


def checked_at() -> float | None:
    """When the upkeep's last completed check started; None before one finished."""
    with closing(connect()) as database:
        (started,) = database.execute(
            "SELECT MAX(started_at) FROM job_runs WHERE job_id = ? AND status = 'ok'",
            (memory_upkeep.JOB,),
        ).fetchone()
    return None if started is None else float(started)


def daily(home: Path) -> list[Json]:
    folder = home / "memories" / "daily"
    if not folder.exists():
        return []
    return [
        json.loads(line)
        for path in sorted(folder.glob("*.jsonl"))
        for line in path.read_text().splitlines()
    ]


def upkeeps(fake_openai: FakeOpenAI) -> list[Json]:
    return [body for body in fake_openai.side_requests if is_memory_upkeep_call(body)]


def mail_connected(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, envelopes: Passes
) -> None:
    """The user's Google, connected and read back with nothing in it."""
    config.save_rep_timezone("UTC")
    connect_google(rpc, browser, fake_google, USER)
    looked(envelopes, lambda: rpc.call("rolodex.pages")["first_fill"]["done"] is True)
    until(lambda: checked_at() == at(3).timestamp(), "the upkeep's first check")


def priya_and_the_users_reply(fake_google: FakeGoogle, reply: str) -> None:
    """Priya asks about pricing at 10:00 and the user answers at 10:15."""
    mailbox = fake_google.mailbox(USER)
    mailbox.add(
        Mail(
            "t-pricing",
            sender="Priya Shah <priya@northwind.com>",
            to=USER,
            subject="Pricing",
            text="Our budget is $30 a seat and we always sign annual contracts.",
            date="Fri, 09 Oct 2026 10:00:00 +0000",
            received=int(at(10).timestamp() * 1000),
        )
    )
    mailbox.add(
        Mail(
            "t-pricing",
            sender=f"Dana <{USER}>",
            to="Priya Shah <priya@northwind.com>",
            subject="Re: Pricing",
            text=reply,
            date="Fri, 09 Oct 2026 10:15:00 +0000",
            received=int(at(10, 15).timestamp() * 1000),
            labels=("SENT",),
        )
    )


def you_said(words: str, learning: str, *, message_id: str = "t-pricing-2") -> ToolCall:
    return ToolCall(
        "SubmitUserFact",
        {
            "account": USER,
            "thread_id": "t-pricing",
            "message_id": message_id,
            "kind": "fact",
            "learning": learning,
            "words": words,
        },
    )


def answers(fake_openai: FakeOpenAI, tool: str) -> list[Json]:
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


def read_by_the_hourly_reading(
    fake_openai: FakeOpenAI, clock: MovableClock, envelopes: Passes, *calls: ToolCall
) -> list[Json]:
    """The 11:00 reading reads the pricing thread and makes `calls`; what SubmitUserFact
    answered."""
    clock.now = at(10, 16)
    until(lambda: checked_at() == at(10, 16).timestamp(), "the upkeep's check")
    looked(envelopes, lambda: "priya@northwind.com" in [row[0] for row in to_read()])
    fake_openai.reply(ToolCall("ReadEmailThread", {"thread_id": "t-pricing", "account": USER}))
    fake_openai.reply(*calls)
    fake_openai.reply("Read Priya.")
    clock.now = at(11)
    until(lambda: ended("nightly") == ["completed"], "the hourly reading")
    return answers(fake_openai, "SubmitUserFact")


def the_upkeep_moves_pricing_in(
    fake_openai: FakeOpenAI, clock: MovableClock, home: Path, handed: str
) -> None:
    """The 12:00 upkeep moves the handed-over line `handed` into Facts."""
    fake_openai.reply(
        {
            "learnings": [
                {
                    "kind": "fact",
                    "section": "facts",
                    "scope": "always",
                    "change": "add",
                    "line": "Pricing is $50 a seat",
                    "replaces": None,
                    "words": "our pricing is now $50 a seat",
                    "message_id": handed,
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
        lambda: lines_on_disk(home, "MEMORY.md") != [] and checked_at() == at(12, 15).timestamp(),
        "the upkeep's move",
    )


SASHA_PAGE = (
    "---\nkind: person\nname: Sasha\nupdated: 2026-10-09\n---\n\n# Sasha\n\n"
    "The user's company's CTO. **You said** (2026-10-09): Sasha is the new CTO.\n\n"
    "Uncertainties: his surname, which no source gives.\n"
)


def message_saying(words: str) -> int:
    with closing(connect()) as database:
        row = database.execute(
            "SELECT id FROM messages WHERE role = 'user' AND content LIKE ? ORDER BY id DESC",
            (f"%{words}%",),
        ).fetchone()
    assert row is not None, words
    return int(row[0])


def upkeep_read(session_id: str) -> bool:
    """Whether the upkeep has recorded reading the session."""
    with closing(connect()) as database:
        return (
            database.execute(
                "SELECT 1 FROM memory_upkeep_read WHERE session_id = ?", (session_id,)
            ).fetchone()
            is not None
        )
