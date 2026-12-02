"""A card's action the user decided just before Forget everything goes on, since stopping it partway
could leave their app half changed, but Forget everything waits for it to end before it deletes
anything, so nothing the action writes outlives the delete; one decided while Forget everything
runs writes nothing then and is carried out once it has finished, unless its card went with what
Forget everything deleted (docs/adr/2026-11-09-engine-services-declare-what-they-need.md)."""

import asyncio
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import AbstractAsyncContextManager, closing
from dataclasses import dataclass, field
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.api import app as engine_app
from atlas.api import background_loops
from atlas.api.group_presses import GroupPresses
from atlas.one_off_tasks import OneOffTasks
from atlas.store import forget_everything
from atlas.store.approvals import Card, create_card, find_card
from atlas.store.db import connect
from atlas.store.forgetting import Forgetting, Phase, Step
from atlas.store.rolodex_pages import Change, read, write
from atlas.store.sessions import create_session
from tests.api.rpc import Json, Rpc, RpcError
from tests.api.test_ws_approvals import decide
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import HANG_GUARD, quiet_for, until

RAJ = """---
kind: person
name: Raj Mehta
handles: [raj@northwind.com]
updated: 2026-10-23
---

# Raj Mehta

Uncertainties: none.
"""
DANA = RAJ.replace("Raj Mehta", "Dana Lee").replace("raj@", "dana@")
NEW_PAGE = "people/dana-lee.md"


@pytest.fixture
def action_held(monkeypatch: pytest.MonkeyPatch) -> dict[str, threading.Event]:
    """The card's action, carried out through the tools, held partway: a second after it was
    reached it writes a Rolodex page (`quiet` set when none of Forget everything's steps ran in
    that second), then carries out the card as it would have."""
    held = {
        "reached": threading.Event(),
        "steps_ran": threading.Event(),
        "quiet": threading.Event(),
        "wrote": threading.Event(),
    }
    carry_out = engine_app.execute_reviewed

    async def partway(card: Card, context: Any) -> Card:
        held["reached"].set()
        if await asyncio.to_thread(quiet_for, 1.0, held["steps_ran"].is_set):
            held["quiet"].set()
        write([Change(NEW_PAGE, DANA)], by="atlas", why="the user's ask")
        held["wrote"].set()
        return await carry_out(card, context)

    async def last(_forgetting: Forgetting) -> None:
        held["steps_ran"].set()

    monkeypatch.setattr(engine_app, "execute_reviewed", partway)
    monkeypatch.setattr(
        forget_everything,
        "DECLARED",
        (*forget_everything.DECLARED, Step("last", Phase.AFTER_EVERY_RUN, last)),
    )
    return held


def test_a_card_action_going_as_forget_everything_starts_leaves_nothing_it_wrote(
    fake_openai: FakeOpenAI, rpc: Rpc, action_held: dict[str, threading.Event]
) -> None:
    write([Change("people/raj-mehta.md", RAJ)], by="atlas", why="reading")
    raj = read("people/raj-mehta.md")
    assert raj is not None
    fake_openai.reply(
        ToolCall(
            "UpdateRolodex",
            {
                "action": "write",
                "files": [{"path": "people/raj-mehta.md", "text": None, "version": raj.version}],
                "why": "the user's ask",
                "users_word": "Delete Raj",
            },
        )
    )
    fake_openai.reply("It waits on your card.")
    events = rpc.submit(rpc.call("session.create")["session_id"], "Delete Raj")
    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    fake_openai.reply("Raj is gone.")
    decide(rpc, card, "approve")
    assert action_held["reached"].wait(HANG_GUARD)

    rpc.call("rep.forget")  # allow-word: rep - the method's name

    assert action_held["wrote"].wait(HANG_GUARD)
    # Nothing was deleted while the action wrote, and nothing it wrote is left.
    assert action_held["quiet"].is_set()
    assert read(NEW_PAGE) is None


@pytest.fixture
def other(client: TestClient) -> Iterator[Rpc]:
    """A second window on the engine, for what the user does while the first waits on Forget
    everything."""
    with client.websocket_connect("/ws") as socket:
        yield Rpc(socket)


@dataclass
class Carried:
    """Each card's action carried out through the tools, by card id; each time one asked to begin
    writing (`OneOffTasks.writing`), and Forget everything holding. The action of the card `hold`
    names stays partway, inside its write, until `let_go` is set."""

    cards: list[str] = field(default_factory=list[str])
    asked: threading.Semaphore = field(default_factory=lambda: threading.Semaphore(0))
    holding: threading.Event = field(default_factory=threading.Event)
    held: threading.Event = field(default_factory=threading.Event)
    let_go: threading.Event = field(default_factory=threading.Event)
    hold: str | None = None


@pytest.fixture
def carried(monkeypatch: pytest.MonkeyPatch) -> Carried:
    carried = Carried()
    carry_out = engine_app.execute_reviewed
    writing = OneOffTasks.writing
    hold = OneOffTasks.hold

    async def counted(card: Card, context: Any) -> Card:
        carried.cards.append(card.id)
        if card.id == carried.hold:
            carried.held.set()
            await asyncio.to_thread(carried.let_go.wait, HANG_GUARD)
        return await carry_out(card, context)

    def asked(one_offs: OneOffTasks) -> AbstractAsyncContextManager[None]:
        carried.asked.release()
        return writing(one_offs)

    def holding(one_offs: OneOffTasks) -> list[asyncio.Future[Any]]:
        stopped = list[asyncio.Future[Any]](hold(one_offs))
        carried.holding.set()
        return stopped

    monkeypatch.setattr(engine_app, "execute_reviewed", counted)
    monkeypatch.setattr(OneOffTasks, "writing", asked)
    monkeypatch.setattr(OneOffTasks, "hold", holding)
    return carried


def _delete_card(rpc: Rpc, fake_openai: FakeOpenAI, path: str, text: str, name: str) -> Json:
    """A chat where the user asks Atlas to delete `name`'s Rolodex page, held on its card."""
    write([Change(path, text)], by="atlas", why="reading")
    page = read(path)
    assert page is not None
    fake_openai.reply(
        ToolCall(
            "UpdateRolodex",
            {
                "action": "write",
                "files": [{"path": path, "text": None, "version": page.version}],
                "why": "the user's ask",
                "users_word": f"Delete {name}",
            },
        )
    )
    fake_openai.reply("It waits on your card.")
    events = rpc.submit(rpc.call("session.create")["session_id"], f"Delete {name}")
    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    return card


def _ended(card_id: str) -> Card:
    """The card once it has ended, as the engine stored it."""

    def found() -> Card | None:
        with closing(connect()) as database:
            card = find_card(database, card_id)
        return card if card is not None and card.status != "sending" else None

    return until(found)


def _forget_held(monkeypatch: pytest.MonkeyPatch, *, deletes: bool) -> threading.Event:
    """Forget everything held at its first step until the event returned is set; it deletes
    nothing when not `deletes`, so the card stays as one it keeps."""
    go_on = threading.Event()

    async def held(_forgetting: Forgetting) -> None:
        await asyncio.to_thread(go_on.wait, HANG_GUARD)

    first = Step("held", Phase.BEFORE_THE_SESSIONS, held)
    declared = forget_everything.DECLARED if deletes else ()
    monkeypatch.setattr(forget_everything, "DECLARED", (first, *declared))
    return go_on


def test_a_card_approved_while_forget_everything_runs_is_carried_out_once_it_has_finished(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    other: Rpc,
    carried: Carried,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    go_on = _forget_held(monkeypatch, deletes=False)
    card = _delete_card(other, fake_openai, "people/raj-mehta.md", RAJ, "Raj")
    fake_openai.reply("Raj is gone.")

    forgetting = rpc.send("rep.forget")  # allow-word: rep - the method's name
    assert carried.holding.wait(HANG_GUARD)
    decide(other, card, "approve")
    assert carried.asked.acquire(timeout=HANG_GUARD)
    go_on.set()
    rpc.answer(forgetting)

    done = _ended(card["id"])
    assert (done.status, done.problem) == ("sent", None)
    assert carried.cards == [card["id"]]
    assert read("people/raj-mehta.md") is None


def test_a_card_approved_while_forget_everything_is_refused_at_its_limit_is_carried_out_once(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    other: Rpc,
    carried: Carried,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Long enough for the second decision to reach the engine while Forget everything waits.
    monkeypatch.setattr(background_loops, "STOPS_WITHIN", 5.0)
    first = _delete_card(other, fake_openai, "people/raj-mehta.md", RAJ, "Raj")
    second = _delete_card(other, fake_openai, NEW_PAGE, DANA, "Dana")
    fake_openai.reply("Raj is gone.")
    fake_openai.reply("Dana is gone.")
    carried.hold = first["id"]
    decide(other, first, "approve")
    assert carried.held.wait(HANG_GUARD)

    forgetting = rpc.send("rep.forget")  # allow-word: rep - the method's name
    assert carried.holding.wait(HANG_GUARD)
    decide(other, second, "approve")
    # The first's write and the second's, refused while Forget everything waits.
    assert carried.asked.acquire(timeout=HANG_GUARD)
    assert carried.asked.acquire(timeout=HANG_GUARD)
    with pytest.raises(RpcError, match="nothing was forgotten"):
        rpc.answer(forgetting)
    carried.let_go.set()

    for card, path in ((first, "people/raj-mehta.md"), (second, NEW_PAGE)):
        done = _ended(card["id"])
        assert (done.status, done.problem) == ("sent", None)
        assert read(path) is None
    assert sorted(carried.cards) == sorted([first["id"], second["id"]])


def test_a_card_whose_chat_forget_everything_deleted_is_not_carried_out_after_it(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    other: Rpc,
    carried: Carried,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    go_on = _forget_held(monkeypatch, deletes=True)
    card = _delete_card(other, fake_openai, "people/raj-mehta.md", RAJ, "Raj")
    fake_openai.reply("Raj is gone.")

    forgetting = rpc.send("rep.forget")  # allow-word: rep - the method's name
    assert carried.holding.wait(HANG_GUARD)
    decide(other, card, "approve")
    assert carried.asked.acquire(timeout=HANG_GUARD)
    go_on.set()
    assert rpc.answer(forgetting)["sessions"] == 1

    # Its chat went, and the card with it: nothing carries it out after.
    assert quiet_for(1.0, lambda: carried.cards)
    with closing(connect()) as database:
        assert find_card(database, card["id"]) is None
    assert "executing approval card" not in caplog.text


def _contact(session: str, email: str) -> Card:
    """A held action in `session` adding `email` to HubSpot, a change that sends nothing, so it
    shares a group with others alike."""
    with closing(connect()) as database:
        return create_card(
            database,
            session_id=session,
            tool_call_id=f"add-{email}",
            connection_id=None,
            account="Atlas",
            kind="tool.action",
            payload={
                "tool": "RunAppAction",
                "arguments": {
                    "app": "hubspot",
                    "action": "crm_contacts__post-/crm/objects/2026-09/contacts",
                    "arguments": {"properties": {"email": email}},
                },
                "evidence": None,
                "device_id": None,
                "context": [],
                "names": {},
            },
            summary=f"Add {email} to HubSpot",
            now=time.time(),
        )


def test_a_press_whose_cards_went_with_forget_everything_is_let_go(
    rpc: Rpc,
    other: Rpc,
    carried: Carried,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A card group's press decided as Forget everything deletes its chat holds none of its
    cards after, though none of them settles (formal/card_group_press, NoPressHeldForever)."""
    presses: list[GroupPresses] = []
    pressing = GroupPresses.pressing

    def seen(self: GroupPresses) -> Any:
        presses.append(self)
        return pressing(self)

    monkeypatch.setattr(GroupPresses, "pressing", seen)
    go_on = _forget_held(monkeypatch, deletes=True)
    session = uuid.uuid4().hex
    with closing(connect()) as database:
        create_session(database, session, source="chat", model="gpt", now=time.time())
    cards = [_contact(session, email) for email in ("sam@acme.example", "dana@acme.example")]
    [group] = {card["group"] for card in rpc.call("approval.list")["cards"]}
    assert group is not None

    forgetting = rpc.send("rep.forget")  # allow-word: rep - the method's name
    assert carried.holding.wait(HANG_GUARD)
    other.call(
        "approval.decide_all",
        {"cards": [{"approval_id": card.id} for card in cards], "decision": "approve"},
    )
    assert carried.asked.acquire(timeout=HANG_GUARD)
    assert carried.asked.acquire(timeout=HANG_GUARD)
    go_on.set()
    rpc.answer(forgetting)

    [press] = presses
    until(lambda: not press.holding())
    assert carried.cards == []
