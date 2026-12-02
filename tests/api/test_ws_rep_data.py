"""Privacy's two doors over /ws: every session the rep had with Atlas and its memory of them, as
one export (rep.export), or forgotten for good (rep.forget)."""

import sqlite3
import time
import uuid
from contextlib import closing

from atlas.memory import your_voice
from atlas.memory.store import MemoryStore
from atlas.store import approvals, rolodex_forgotten, trail_seen
from atlas.store.db import connect
from atlas.store.left_out import left_out_among
from atlas.store.rolodex_pages import Change, write
from atlas.store.sessions import create_session
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI


def _chat(fake_openai: FakeOpenAI, rpc: Rpc, text: str, reply: str) -> str:
    fake_openai.reply(reply)
    session_id: str = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, text)
    return session_id


def _remember() -> None:
    held = MemoryStore()
    held.add("user", "Priya leads sales at Acme.")
    held.add("memory", "Acme renews in March.")
    your_voice.save("Short, warm emails.", at=100.0)


def test_the_export_holds_each_chat_as_the_rep_saw_it_and_atlass_memory_of_them(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    chat = _chat(fake_openai, rpc, "How is Acme doing?", "Acme renews in March.")
    _remember()

    exported = rpc.call("rep.export")

    assert [(s["id"], s["kind"]) for s in exported["sessions"]] == [(chat, "chat")]
    assert [(m["said_by"], m["text"]) for m in exported["sessions"][0]["messages"]] == [
        ("you", "How is Acme doing?"),
        ("atlas", "Acme renews in March."),
    ]
    assert exported["memory"] == {
        "about_you": ["Priya leads sales at Acme."],
        "notes": ["Acme renews in March."],
        "your_voice": "Short, warm emails.",
    }


def test_forget_deletes_every_session_the_export_holds_and_the_memory(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _chat(fake_openai, rpc, "How is Acme doing?", "Acme renews in March.")
    _chat(fake_openai, rpc, "And Globex?", "Globex went quiet.")
    _remember()

    assert rpc.call("rep.forget") == {"sessions": 2, "memory": True, "kept_left_out": 0}

    assert rpc.call("session.list")["sessions"] == []
    assert rpc.call("rep.export")["sessions"] == []
    assert rpc.call("rep.export")["memory"] == {"about_you": [], "notes": [], "your_voice": None}


def test_forget_with_nothing_to_forget_says_so(rpc: Rpc) -> None:
    assert rpc.call("rep.forget") == {"sessions": 0, "memory": False, "kept_left_out": 0}


def _card(database: sqlite3.Connection, tool_call_id: str) -> str:
    """A card Atlas's own work drafted, in a session no chat list shows."""
    session_id = uuid.uuid4().hex
    create_session(database, session_id, source="job", model="test", now=100.0)
    return approvals.create_card(
        database,
        session_id=session_id,
        tool_call_id=tool_call_id,
        connection_id=None,
        account="dana@northwind.io",
        kind="email.send",
        payload={"to": ["priya@acme.com"], "subject": "Times", "body": "Thursday? Bring the deck."},
        summary="Email to priya@acme.com: Times",
        now=100.0,
    ).id


def test_forget_takes_the_reps_words_kept_beside_atlass_work(rpc: Rpc) -> None:
    with closing(connect()) as database:
        routines_card = _card(database, "call-1")
        _card(database, "calendar.offer")
        _card(database, "calendar.send_link")
        trail_seen.mark_seen(database, ["card:anything"], now=time.time())
    rpc.call(
        "approval.value",
        {"approval_id": routines_card, "amount_cents": 3_000_000, "currency": "USD"},
    )

    rpc.call("rep.forget")

    waiting = {card["id"]: card for card in rpc.call("approval.list")["cards"]}
    assert set(waiting) == {routines_card}  # The rep's notes to guests went with their asks.
    assert waiting[routines_card]["value"] is None  # Their own figure went; Atlas had none.
    with closing(connect()) as database:
        assert trail_seen.seen_ids(database) == set()


def test_the_export_holds_the_rolodex_and_forget_deletes_it(rpc: Rpc) -> None:
    page = (
        "---\nkind: person\nname: Priya Shah\nupdated: 2026-10-23\n---\n\n# Priya Shah\n"
        "\nUncertainties: none.\n"
    )
    write([Change("people/priya-shah.md", page)], by="atlas", why="reading")
    with closing(connect()) as database:
        rolodex_forgotten.mark(database, [rolodex_forgotten.of_handle("tom@northwind.com")], now=1)

    exported = {f["path"]: f["text"] for f in rpc.call("rep.export")["rolodex"]}
    assert exported["people/priya-shah.md"] == page

    rpc.call("rep.forget")

    assert "people/priya-shah.md" not in {f["path"] for f in rpc.call("rep.export")["rolodex"]}
    # Not even who the user said to forget is kept.
    with closing(connect()) as database:
        assert database.execute("SELECT count(*) FROM rolodex_forgotten").fetchone() == (0,)


def test_forget_keeps_who_asked_not_to_be_written_to_by_their_address_alone(rpc: Rpc) -> None:
    page = (
        "---\nkind: person\nname: Tom Reed\nhandles: [tom@northwind.com]\n"
        "left_out: {by: them, source: reply, why: asked to stop}\n"
        "updated: 2026-10-23\n---\n\n# Tom Reed\n\n- Asked for the pilot's price.\n"
        "\nUncertainties: none.\n"
    )
    write([Change("people/tom-reed.md", page)], by="atlas", why="reading")

    assert rpc.call("rep.forget")["kept_left_out"] == 1

    (kept,) = [f for f in rpc.call("rep.export")["rolodex"] if f["path"].startswith("people/")]
    assert "Tom Reed" not in kept["text"] and "tom@northwind.com" in kept["text"]
    assert [address for address, _ in left_out_among(["tom@northwind.com"])] == [
        "tom@northwind.com"
    ]
