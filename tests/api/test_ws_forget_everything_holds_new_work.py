"""Atlas starts no new work while Forget everything runs, and carries on once it's done: a routine's
run and a chat coming partway through Forget everything wait, the chat told so, and first
discovery's next look at a forgotten email, let come partway, comes only once it has finished,
since every background loop is stopped meanwhile; so none keeps what it read, and then each runs
as it would have (docs/adr/2026-11-09-forget-everything-holds-new-work.md). An answer held the
same way: `test_ws_held_runs_keep_their_message.py`."""

import asyncio
import threading
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.api import first_discovery
from atlas.connections.reach import Using
from atlas.harness.agent import Agent
from atlas.store import first_discovery as discovery_store
from atlas.store import forget_everything
from atlas.store.db import connect
from atlas.store.forgetting import Forgetting, Phase, Step
from tests.api.atlas_card_results import settled
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.table_scan import rows_holding
from tests.fakes.clock import MovableClock
from tests.fakes.discovery_scripts import script_discovery
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.google_data import Mail
from tests.waits import HANG_GUARD, until

# What Sarah's email asked, which first discovery read before Forget everything and its next
# look reads again.
SARAH_ASKED = "Please send the Northwind order form by Friday"
# What Dana's email said, which the routine's run reads.
SAM = "Sam Lee is now CEO of Acme"
# What Lee's email said, which the user's chat reads.
PRIYA = "Priya Rao joined Globex as CFO"
WORDS = (SARAH_ASKED, SAM, PRIYA)
ASKED = "What did Lee tell me about Globex?"
SAYS = "Atlas will start on this once Forget everything has finished."


@dataclass
class Partway:
    """Forget everything held after its last step until `go_on`; `reached` once it is, and what
    each of `WORDS` was left in (table: rows) as it finished."""

    reached: threading.Event = field(default_factory=threading.Event)
    go_on: threading.Event = field(default_factory=threading.Event)
    left: dict[str, dict[str, int]] = field(default_factory=dict[str, dict[str, int]])


@pytest.fixture
def partway(monkeypatch: pytest.MonkeyPatch) -> Iterator[Partway]:
    held = Partway()

    async def wait(forgetting: Forgetting) -> None:
        held.reached.set()
        await asyncio.to_thread(held.go_on.wait)
        held.left.update({words: rows_holding(forgetting.database, words) for words in WORDS})

    monkeypatch.setattr(
        forget_everything,
        "DECLARED",
        (*forget_everything.DECLARED, Step("partway", Phase.AFTER_EVERY_RUN, wait)),
    )
    yield held
    # A test that fails partway lets Forget everything finish, so the engine can stop.
    held.go_on.set()


@pytest.fixture
def next_look(monkeypatch: pytest.MonkeyPatch) -> threading.Event:
    """First discovery's look after its first waits until the test lets it come."""
    collect = first_discovery.collect
    let = threading.Event()

    async def gated(agent: Agent, using: Using) -> None:
        if let.is_set() or not discovery_store.findings(using.database):
            await collect(agent, using)

    monkeypatch.setattr(first_discovery, "collect", gated)
    return let


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(datetime(2026, 10, 9, 3, 0, tzinfo=UTC))


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True, "discover_mail": True, "run_briefs": False}


@pytest.fixture
def other(client: TestClient) -> Iterator[Rpc]:
    """A second window on the engine, for what happens while the first waits on Forget
    everything."""
    with client.websocket_connect("/ws") as socket:
        yield Rpc(socket)


def _mail(google: FakeGoogle, clock: MovableClock) -> None:
    now = clock().timestamp()
    box = google.mailbox("me@acme.com")
    box.add(
        Mail(
            "order-form",
            sender="Sarah Kim <sarah@northwind.com>",
            to="me@acme.com",
            subject="Order form",
            text=f"{SARAH_ASKED}. It comes to me now.",
            received=int((now - 4 * 86400) * 1000),
        )
    )
    for thread, sender, text in (
        ("promotion", "Dana <dana@globex.com>", f"Congrats on the promotion! Also: {SAM}."),
        ("globex", "Lee <lee@globex.com>", f"News: {PRIYA}."),
    ):
        box.add(
            Mail(
                thread,
                sender=sender,
                to="me@acme.com",
                subject="News",
                text=text,
                received=int((now - 60 * 86400) * 1000),
            )
        )


def _first_look(rpc: Rpc, browser: TestClient, google: FakeGoogle, model: FakeOpenAI) -> None:
    """Connecting the mailbox starts first discovery, whose first look brings Sarah's ask."""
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
    )
    connect_google(rpc, browser, google, "me@acme.com")
    until(lambda: rpc.call("discovery.status")["findings"] and not _at_work(rpc))


def _routine(rpc: Rpc, model: FakeOpenAI) -> str:
    """A weekly routine whose run reads Dana's email; its id."""

    def in_its_run(body: dict[str, Any]) -> bool:
        return "This run of Weekly news" in str(body.get("input"))

    model.reply(
        ToolCall("ReadEmailThread", {"account": "me@acme.com", "thread_id": "promotion"}),
        when=in_its_run,
    )
    model.reply("Nothing that needs you this week.", when=in_its_run)
    return str(
        rpc.call(
            "routine.save",
            {
                "name": "Weekly news",
                "instruction": "Look over the week's news from customers",
                "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
            },
        )["routine"]["id"]
    )


def _chat(rpc: Rpc, model: FakeOpenAI) -> str:
    """The user asks in a new chat what Lee said, which Atlas reads Lee's email for; the chat."""

    def in_the_chat(body: dict[str, Any]) -> bool:
        return ASKED in str(body.get("input"))

    model.reply(
        ToolCall("ReadEmailThread", {"account": "me@acme.com", "thread_id": "globex"}),
        when=in_the_chat,
    )
    model.reply("Lee says Globex has a new CFO.", when=in_the_chat)
    session = str(rpc.call("session.create")["session_id"])
    assert rpc.submit(session, ASKED)[-1]["payload"]["text"] == SAYS
    return session


def _at_work(rpc: Rpc) -> list[str]:
    return [t["id"] for t in rpc.call("task.list")["tasks"] if t["status"] in {"ready", "running"}]


def test_work_that_comes_while_forget_everything_runs_waits_until_it_has_finished(
    rpc: Rpc,
    other: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    partway: Partway,
    next_look: threading.Event,
) -> None:
    config.save_rep_timezone("UTC")  # allow-word: rep - the setting's name
    _mail(fake_google, clock)
    _first_look(rpc, browser, fake_google, fake_openai)
    routine = _routine(rpc, fake_openai)
    before = {t["id"] for t in rpc.call("task.list")["tasks"]}

    forgetting = rpc.send("rep.forget")  # allow-word: rep - the method's name
    assert partway.reached.wait(HANG_GUARD)
    # Partway through: first discovery's next look may come, the user runs the routine and asks
    # in a new chat.
    next_look.set()
    run = str(other.call("routine.run", {"routine_id": routine})["task_id"])
    chat = _chat(other, fake_openai)
    came = [t for t in other.call("task.list")["tasks"] if t["id"] not in before]
    assert sorted(t["status"] for t in came) == ["ready"] * 2
    partway.go_on.set()
    rpc.answer(forgetting)

    # None read anything while Forget everything ran.
    assert partway.left == {words: {} for words in WORDS}
    # Once it finished, each ran as it would have.
    assert settled(rpc, run)["task"]["status"] == "completed"
    _answered(rpc, chat)
    until(
        lambda: (
            all(a["complete"] for a in rpc.call("discovery.status")["accounts"])
            and not _at_work(rpc)
        )
    )
    with closing(connect()) as database:
        assert all(rows_holding(database, words) for words in WORDS)


def _answered(rpc: Rpc, session: str) -> None:
    until(
        lambda: (
            [t["status"] for t in rpc.call("task.list")["tasks"] if t["session_id"] == session]
            == ["completed"]
        )
    )
