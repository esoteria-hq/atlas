"""UpdateMemory atomic replace action: updates one fact in place under MemoryStore's lock while
keeping every write guard (user-only runs, old_fact required, stated name, Vault, forgotten
Rolodex, and Preferences level)."""

import asyncio
import json
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from atlas.memory.store import MemoryStore
from atlas.store import db, rolodex_forgotten, sessions
from atlas.tools import memory as memory_tool
from atlas.tools.registry import ToolContext
from atlas.tools.step_words import StepWords, step_words


def _context(
    database: Any,
    *,
    session_id: str = "chat-replace",
    memory_writes: Any = "full",
    now: float = 1_797_000_000.0,
) -> ToolContext:
    return ToolContext(
        session_id=session_id,
        memory=MemoryStore(
            session_id=session_id,
            clock=lambda: datetime.fromtimestamp(now, tz=UTC),
        ),
        database=database,
        memory_writes=memory_writes,
    )


def _call(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    return json.loads(asyncio.run(memory_tool.update_memory(args, ctx)))


def test_replace_atomically_updates_fact_in_place_and_preserves_other_lines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    with closing(db.connect()) as database:
        ctx = _context(database)
        first = _call(
            ctx,
            {"action": "write", "section": "Notes", "fact": "Lives in Austin, Texas."},
        )
        second = _call(
            ctx,
            {"action": "write", "section": "Notes", "fact": "Prefers morning flights."},
        )
        assert first["success"] is True and second["success"] is True

        replaced = _call(
            ctx,
            {
                "action": "replace",
                "section": "Notes",
                "old_fact": "Lives in Austin",
                "fact": "Lives in New York City.",
            },
        )
        assert replaced["success"] is True, replaced
        assert replaced["replaced_entry"] == "Lives in Austin, Texas."
        entries = ctx.memory.entries("user")
        assert "Lives in New York City." in entries
        assert "Lives in Austin, Texas." not in entries
        assert "Prefers morning flights." in entries


def test_replace_refuses_missing_or_unmatched_old_fact_without_losing_original(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    with closing(db.connect()) as database:
        ctx = _context(database)
        _call(ctx, {"action": "write", "section": "Facts", "fact": "Acme renews in May."})

        missing = _call(
            ctx,
            {"action": "replace", "section": "Facts", "fact": "Acme renews in June."},
        )
        assert missing["success"] is False
        assert "'old_fact' is required" in missing["error"]

        unmatched = _call(
            ctx,
            {
                "action": "replace",
                "section": "Facts",
                "old_fact": "Globex renews",
                "fact": "Acme renews in June.",
            },
        )
        assert unmatched["success"] is False
        assert ctx.memory.entries("memory") == ["Acme renews in May."]


def test_replace_is_refused_in_background_heard_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    with closing(db.connect()) as database:
        full_ctx = _context(database, memory_writes="full")
        _call(full_ctx, {"action": "write", "section": "Facts", "fact": "Acme renews in May."})

        heard_ctx = _context(database, memory_writes="heard")
        refused = _call(
            heard_ctx,
            {
                "action": "replace",
                "section": "Facts",
                "old_fact": "Acme renews in May.",
                "fact": "Acme renews in July.",
            },
        )
        assert refused["success"] is False
        assert "can't change memory" in refused["error"]
        assert full_ctx.memory.entries("memory") == ["Acme renews in May."]


def test_replace_enforces_stated_name_forgotten_rolodex_and_preference_level_guards(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    now = 1_797_000_000.0
    with closing(db.connect()) as database:
        sid = "chat-guards"
        sessions.create_session(database, sid, source="chat", model="gpt-test", now=now)
        sessions.add_message(
            database, sid, sessions.Message("user", "My name is Dana Kim."), now=now
        )
        ctx = _context(database, session_id=sid, now=now)
        _call(
            ctx,
            {
                "action": "write",
                "section": "Name",
                "fact": "Dana Kim",
                "users_word": "My name is Dana Kim.",
            },
        )
        _call(ctx, {"action": "write", "section": "Facts", "fact": "Key partner is Northwind."})
        _call(ctx, {"action": "write", "section": "Preferences", "fact": "Drafts under 120 words."})

        # Stated name guard still applies on replace.
        bad_name = _call(
            ctx,
            {"action": "replace", "section": "Name", "old_fact": "Dana Kim", "fact": "Alex Doe"},
        )
        assert bad_name["success"] is False
        assert "user's name" in bad_name["error"]

        # Forgotten Rolodex entity cannot be smuggled in through replace.
        rolodex_forgotten.mark(
            database,
            [rolodex_forgotten.of_words("Tom Reed")],
            now=now,
        )
        forgotten = _call(
            ctx,
            {
                "action": "replace",
                "section": "Facts",
                "old_fact": "Key partner is Northwind.",
                "fact": "Key partner is Tom Reed at Northwind.",
            },
        )
        assert forgotten["success"] is False
        assert "Tom Reed" in forgotten["error"]

        # Level-only preference is refused on replace.
        bad_pref = _call(
            ctx,
            {
                "action": "replace",
                "section": "Preferences",
                "old_fact": "Drafts under 120 words.",
                "fact": "Be quieter and bring me less.",
            },
        )
        assert bad_pref["success"] is False
        assert "SetWritingFirst" in bad_pref["error"]


def test_step_words_for_replace_action() -> None:
    words = step_words(
        "UpdateMemory",
        {"action": "replace", "section": "Notes", "old_fact": "Austin", "fact": "Lives in NYC."},
    )
    assert words == StepWords(
        doing="Updating “Lives in NYC.” about you",
        did="Updated “Lives in NYC.” about you",
    )
