"""Forget everything over /ws, as the engine wires it: the memory and its drift
copies, the daily files and Heard, not yet kept, Archived memory and the "don't relearn" markers
go first, then the store's part (`tests/store/test_forget_everything.py` checks every table),
with this engine stopping what it names: the Open item's check routine deleted as
`routine.delete` does it, the Rolodex reading's session gone. The answer counts who was kept Left
out; pressing it again ends the same (.scratch/atlas-memory/spec.md, Remove and Forget), so one
that broke partway runs again under its key and is never said to have changed nothing."""

import sqlite3
from contextlib import closing
from typing import Any

import pytest

from atlas import paths
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.request_keys import UNKNOWN
from atlas.memory import heard, learnings
from atlas.store import forget_hold, routines
from atlas.store.db import connect
from atlas.store.sessions import find_session
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.store.a_users_work import fill
from tests.store.work_origins import asked


def _held(rpc: Rpc, database: sqlite3.Connection, ids: dict[str, str]) -> dict[str, Any]:
    """What Atlas holds after Forget everything, of what the engine forgets itself."""
    check = routines.find(database, ids["check"])
    return {
        "memory": [p["kind"] for p in rpc.call("memory.overview")["points"]],
        "drift copies": sorted(p.name for p in paths.memories_dir().glob("*.bak*")),
        "daily files": sorted(p.name for p in paths.daily_dir().glob("*"))
        if paths.daily_dir().exists()
        else [],
        "heard": heard.waiting(),
        "markers": rpc.call("memory.markers")["markers"],
        "archived memory": [
            fact
            for fact in learnings.search("Dana imaging", 50, forgotten=lambda _: False)
            if fact.get("archived")
        ],
        "Open item check": check is not None and check.deleted,
        "reading's session": find_session(database, ids["reading"]),
        "glances": database.execute("SELECT COUNT(*) FROM glances").fetchone()[0],
    }


def test_forget_everything_empties_the_memory_and_stops_what_the_store_names(
    rpc: Rpc,
) -> None:
    with closing(connect()) as database:
        ids = fill(database)

        assert rpc.call("rep.forget")["kept_left_out"] == 2
        once = _held(rpc, database, ids)

        assert once == {
            "memory": ["brief_meetings"],
            "drift copies": [],
            "daily files": [],
            "heard": [],
            "markers": [],
            "archived memory": [],
            "Open item check": True,
            "reading's session": None,
            "glances": 0,
        }

        assert rpc.call("rep.forget") == {"sessions": 0, "memory": False, "kept_left_out": 2}
        assert _held(rpc, database, ids) == once


def test_forget_everything_turned_down_before_it_began_says_nothing_changed(rpc: Rpc) -> None:
    with forget_hold.holding(), pytest.raises(RpcError) as refused:
        rpc.call("rep.forget", {"request_key": "forget-while-held"})

    assert refused.value.code == RpcErrorCode.NOTHING_CHANGED
    assert rpc.call("request.status", {"request_key": "forget-while-held"}) == {
        "outcome": "refused"
    }


def test_forget_everything_turned_down_for_a_memory_file_it_cant_read_says_why_in_a_sentence(
    rpc: Rpc,
) -> None:
    # Settings shows the reason as it comes, then "Nothing was deleted."
    paths.memory_file().parent.mkdir(parents=True, exist_ok=True)
    paths.memory_file().write_bytes(b"\xff\xfe not text")

    with pytest.raises(RpcError) as refused:
        rpc.call("rep.forget", {"request_key": "forget-unreadable"})

    assert refused.value.code == RpcErrorCode.NOTHING_CHANGED
    assert refused.value.message == "A memory file can't be read, so neither was emptied."


def _chats_some_forgotten_before_it_broke(
    rpc: Rpc, database: sqlite3.Connection, machine: FakeCloudComputer
) -> list[str]:
    """Three of the user's chats, and a Forget everything under `forget-broke` that broke as the
    second went: its cleanup came back as the engine's database was held by another writer.
    Gives back the chats."""
    chats = [asked(database, words).session_id for words in ("Renew Acme", "Globex", "Initech")]
    machine.breaks_on("/tasks/delete", sqlite3.OperationalError("database is locked"), after=1)
    with pytest.raises(RpcError) as broke:
        rpc.call("rep.forget", {"request_key": "forget-broke"})

    assert broke.value.code == RpcErrorCode.INTERNAL_ERROR
    assert sorted(find_session(database, chat) is None for chat in chats) == [False, True, True]
    assert rpc.call("request.status", {"request_key": "forget-broke"}) == {"outcome": "unknown"}
    return chats


def test_forget_everything_that_broke_partway_may_have_happened_and_pressed_again_finishes(
    rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    with closing(connect()) as database:
        chats = _chats_some_forgotten_before_it_broke(rpc, database, fake_cloud_computer)

        # The window keeps Forget everything's key after it broke, so pressing again sends it.
        assert rpc.call("rep.forget", {"request_key": "forget-broke"})["sessions"] == 1
        assert [find_session(database, chat) for chat in chats] == [None, None, None]
        assert rpc.call("request.status", {"request_key": "forget-broke"}) == {"outcome": "done"}


def test_forget_everything_run_again_but_turned_down_still_says_some_may_be_gone(
    rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    with closing(connect()) as database:
        chats = _chats_some_forgotten_before_it_broke(rpc, database, fake_cloud_computer)

        with forget_hold.holding(), pytest.raises(RpcError) as turned_down:
            rpc.call("rep.forget", {"request_key": "forget-broke"})
        # This run changed nothing, but the one before it deleted a chat: not "nothing changed",
        # and said as any outcome the engine can't tell is (the window says it in its own words).
        assert (turned_down.value.code, turned_down.value.message) == (
            RpcErrorCode.OUTCOME_UNKNOWN,
            UNKNOWN,
        )
        assert rpc.call("request.status", {"request_key": "forget-broke"}) == {"outcome": "unknown"}

        assert rpc.call("rep.forget", {"request_key": "forget-broke"})["sessions"] == 1
        assert [find_session(database, chat) for chat in chats] == [None, None, None]
        assert rpc.call("request.status", {"request_key": "forget-broke"}) == {"outcome": "done"}


def test_forget_everything_leaves_no_forgotten_word_in_the_databases_files(rpc: Rpc) -> None:
    # Searched as anyone with the disk could, in any case: the bytes of the database and its
    # write-ahead log, where a deleted row stays in a free page, an old frame or a search index's
    # segment until something overwrites it.
    word = b"zarvoxite"
    database_files = [paths.database(), paths.database().with_name(paths.database().name + "-wal")]
    with closing(connect()) as database:
        asked(database, "Brief me on the Zarvoxite tasting in Leeds")
        assert any(word in f.read_bytes().lower() for f in database_files if f.exists())

        rpc.call("rep.forget")

    held = [f.name for f in database_files if f.exists() and word in f.read_bytes().lower()]
    assert held == []
