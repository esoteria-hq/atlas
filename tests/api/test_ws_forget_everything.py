"""Forget everything over /ws, as the engine wires it."""

import sqlite3
import threading
import time
from collections.abc import Generator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from atlas import config, paths
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.request_keys import UNKNOWN
from atlas.harness import claude_subscription, codex_subscription
from atlas.memory import heard, learnings
from atlas.store import db, forget_everything, forget_hold, routines
from atlas.store.db import connect
from atlas.store.frozen_prompts import frozen_system_prompt
from atlas.store.sessions import find_session
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI
from tests.store.a_users_work import fill
from tests.store.work_origins import asked
from tests.waits import HANG_GUARD


def _held(rpc: Rpc, database: sqlite3.Connection, ids: dict[str, str]) -> dict[str, Any]:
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
    paths.memory_file().parent.mkdir(parents=True, exist_ok=True)
    paths.memory_file().write_bytes(b"\xff\xfe not text")

    with pytest.raises(RpcError) as refused:
        rpc.call("rep.forget", {"request_key": "forget-unreadable"})

    assert refused.value.code == RpcErrorCode.NOTHING_CHANGED
    assert refused.value.message == "A memory file can't be read, so neither was emptied."


def _chats_some_forgotten_before_it_broke(
    rpc: Rpc, database: sqlite3.Connection, machine: FakeCloudComputer
) -> list[str]:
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
        assert (turned_down.value.code, turned_down.value.message) == (
            RpcErrorCode.OUTCOME_UNKNOWN,
            UNKNOWN,
        )
        assert rpc.call("request.status", {"request_key": "forget-broke"}) == {"outcome": "unknown"}

        assert rpc.call("rep.forget", {"request_key": "forget-broke"})["sessions"] == 1
        assert [find_session(database, chat) for chat in chats] == [None, None, None]
        assert rpc.call("request.status", {"request_key": "forget-broke"}) == {"outcome": "done"}


def test_forget_everything_leaves_no_forgotten_word_in_the_databases_files(rpc: Rpc) -> None:
    # A deleted row may stay in the database's free pages or its write-ahead log's old frames.
    word = b"zarvoxite"
    database_files = [paths.database(), paths.database().with_name(paths.database().name + "-wal")]
    with closing(connect()) as database:
        asked(database, "Brief me on the Zarvoxite tasting in Leeds")
        assert any(word in f.read_bytes().lower() for f in database_files if f.exists())

        rpc.call("rep.forget")

    held = [f.name for f in database_files if f.exists() and word in f.read_bytes().lower()]
    assert held == []


def _files_holding(word: bytes) -> list[str]:
    files = [paths.database(), paths.database().with_name(paths.database().name + "-wal")]
    return [f.name for f in files if f.exists() and word in f.read_bytes().lower()]


def _a_brief_frozen_with_the_memory(rpc: Rpc, fake_openai: FakeOpenAI) -> str:
    paths.memory_file().parent.mkdir(parents=True, exist_ok=True)
    paths.memory_file().write_text("## Facts\n- Dana runs the Zarvoxite account.\n")
    config.save_rep_timezone("Asia/Kolkata")
    fake_openai.reply("# Morning brief\nCall Priya first.")
    rpc.call("brief.generate", {"kind": "morning"})
    end = time.monotonic() + HANG_GUARD
    with closing(connect()) as database:
        while time.monotonic() < end:
            frozen = database.execute(
                "SELECT id FROM sessions WHERE system_prompt_hash IS NOT NULL"
            ).fetchall()
            if frozen:
                [(session_id,)] = frozen
                assert "Zarvoxite" in _prompt_of(session_id)
                return session_id
            time.sleep(0.05)
    raise AssertionError("The brief's session never froze its prompt.")


def _prompt_of(session_id: str) -> str:
    with closing(connect()) as database:
        return frozen_system_prompt(database, session_id) or ""


@contextmanager
def _reading(*, for_seconds: float | None = None) -> Generator[None]:
    # A read held open on another connection keeps SQLite from emptying its log.
    reader = sqlite3.connect(paths.database(), isolation_level=None, check_same_thread=False)
    reader.execute("BEGIN")
    reader.execute("SELECT count(*) FROM sessions").fetchone()
    finishing = threading.Timer(for_seconds or 0, lambda: reader.execute("COMMIT"))
    if for_seconds is not None:
        finishing.start()
    try:
        yield
    finally:
        if for_seconds is None:
            reader.execute("COMMIT")
        else:
            finishing.join()
        reader.close()


class _OnAFullDisk:
    """SQLite's VACUUM writes a full copy of the database, so on a full disk it alone fails."""

    def __init__(self) -> None:
        self._connection = db.open_database()

    def execute(self, sql: str, *parameters: Any) -> sqlite3.Cursor:
        if sql == "VACUUM":
            raise sqlite3.OperationalError("database or disk is full")
        return self._connection.execute(sql, *parameters)

    def close(self) -> None:
        self._connection.close()


def _left_on_disk_then_finished(rpc: Rpc, session_id: str, *, broke: RpcError) -> None:
    assert broke.code == RpcErrorCode.INTERNAL_ERROR
    assert rpc.call("request.status", {"request_key": "forget-left-on-disk"}) == {
        "outcome": "unknown"
    }
    assert "Zarvoxite" not in _prompt_of(session_id)

    rpc.call("rep.forget", {"request_key": "forget-left-on-disk"})
    assert rpc.call("request.status", {"request_key": "forget-left-on-disk"}) == {"outcome": "done"}
    assert _files_holding(b"zarvoxite") == []


def test_forget_everything_takes_a_kept_sessions_old_prompt_off_the_disk(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    session_id = _a_brief_frozen_with_the_memory(rpc, fake_openai)

    rpc.call("rep.forget")

    assert "Zarvoxite" not in _prompt_of(session_id)
    assert _files_holding(b"zarvoxite") == []


def test_forget_everything_whose_log_a_reader_held_rebuilds_the_prompts_and_again_finishes(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    session_id = _a_brief_frozen_with_the_memory(rpc, fake_openai)

    with _reading(), pytest.raises(RpcError) as broke:
        rpc.call("rep.forget", {"request_key": "forget-left-on-disk"})

    _left_on_disk_then_finished(rpc, session_id, broke=broke.value)


def test_forget_everything_whose_vacuum_failed_rebuilds_the_prompts_and_again_finishes(
    rpc: Rpc, fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    session_id = _a_brief_frozen_with_the_memory(rpc, fake_openai)

    with monkeypatch.context() as full, pytest.raises(RpcError) as broke:
        full.setattr(forget_everything, "open_database", _OnAFullDisk)
        rpc.call("rep.forget", {"request_key": "forget-left-on-disk"})

    _left_on_disk_then_finished(rpc, session_id, broke=broke.value)


def test_forget_everything_waits_a_moment_for_a_read_to_finish(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    _a_brief_frozen_with_the_memory(rpc, fake_openai)

    with _reading(for_seconds=0.5):
        rpc.call("rep.forget")

    assert _files_holding(b"zarvoxite") == []


def test_forget_everything_answers_other_requests_while_it_waits_on_the_disk(
    rpc: Rpc, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    on_the_disk, let_go, off = threading.Event(), threading.Event(), threading.Event()

    def held_on_the_disk() -> None:
        on_the_disk.set()
        try:
            assert let_go.wait(HANG_GUARD)
            forget_everything.off_the_disk()
        finally:
            off.set()

    monkeypatch.setattr("atlas.api.forgetting.off_the_disk", held_on_the_disk)
    with client.websocket_connect("/ws") as other_socket:
        forgetting = rpc.send("rep.forget")
        assert on_the_disk.wait(HANG_GUARD)
        Rpc(other_socket).call("memory.markers")
        answered_on_the_disk = not off.is_set()
        let_go.set()
        rpc.answer(forgetting)

    assert answered_on_the_disk


def test_forget_everything_signs_out_the_plan_accounts_for_atlas_alone_and_deletes_their_folders(
    rpc: Rpc, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The programs sign out from Atlas's own folders, never from the user's own sign-in, then the
    folders go (docs/adr/2026-12-07-atlas-names-the-account-its-plan-runs-on.md)."""
    folder = tmp_path / "bin"
    folder.mkdir()
    monkeypatch.setenv("PATH", f"{folder}:/usr/bin:/bin")
    for module in (claude_subscription, codex_subscription):
        monkeypatch.setattr(module, "INSTALL_PLACES", ())
    started = tmp_path / "started"
    for program, folder_variable in (("claude", "CLAUDE_CONFIG_DIR"), ("codex", "CODEX_HOME")):
        stand_in = folder / program
        stand_in.write_text(
            f'#!/bin/sh\necho "{program} $* in ${folder_variable}" >> "{started}"\n',
            encoding="utf-8",
        )
        stand_in.chmod(0o755)
    for name in ("claude", "chatgpt"):
        paths.plan_sign_in_dir(name).mkdir(parents=True, mode=0o700)
        (paths.plan_sign_in_dir(name) / "signed-in").write_text("yes", encoding="utf-8")

    rpc.call("rep.forget")

    assert not (paths.atlas_home() / "plans").exists()
    assert sorted(started.read_text(encoding="utf-8").splitlines()) == [
        f"claude auth logout in {paths.plan_sign_in_dir('claude')}",
        f"codex logout in {paths.plan_sign_in_dir('chatgpt')}",
    ]


def test_forget_everything_with_no_plan_account_for_atlas_alone_starts_neither_program(
    rpc: Rpc, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "bin"
    folder.mkdir()
    monkeypatch.setenv("PATH", f"{folder}:/usr/bin:/bin")
    started = tmp_path / "started"
    for program in ("claude", "codex"):
        stand_in = folder / program
        stand_in.write_text(f'#!/bin/sh\necho "{program} $*" >> "{started}"\n', encoding="utf-8")
        stand_in.chmod(0o755)

    rpc.call("rep.forget")

    assert not started.exists()
