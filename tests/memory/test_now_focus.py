"""Unit tests for cached NOW.md Active Focus + Already Handled suppression store."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Sequence
from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import cast

import pytest

from atlas import paths
from atlas.harness import memory_upkeep as upkeep_runner
from atlas.harness.openai_transport import ModelReply, ModelRequest, OpenAITransport
from atlas.memory import forget, now_focus, upkeep
from atlas.memory.daily import Said
from atlas.memory.now_focus import NowFocus
from atlas.memory.upkeep import Learning
from atlas.store import db, jobs, runs, sessions, vault
from atlas.store.usage import Usage

NOW = datetime(2026, 12, 13, 18, 0, tzinfo=UTC)


def test_write_read_render_and_stale_decay() -> None:
    assert now_focus.read() == NowFocus()
    assert now_focus.render_for_prompt(now_focus.read(), now=NOW) == ""

    written = now_focus.write(
        NowFocus(
            active_focus=(
                "Atlas Dec 14 public launch: waiting on capability list and claims checklist",
                "Verify Ohio server alarm atlas-server-2-silent",
            ),
            already_handled=(
                "Sent Orca setup screenshot to Akash on WhatsApp",
                "Just asked about Sakleshpur Airbnb in chat 20m ago",
            ),
        ),
        now=NOW,
    )
    assert paths.now_file().exists()
    loaded = now_focus.read()
    assert loaded.active_focus == written.active_focus
    assert loaded.already_handled == written.already_handled
    assert loaded.updated_at == NOW

    prompt = now_focus.render_for_prompt(loaded, now=NOW + timedelta(hours=2))
    assert "NOW.md" in prompt
    assert "Active focus" in prompt
    assert "Already handled / in-flight right now" in prompt
    assert "Orca setup screenshot" in prompt

    # Stale past 48h decays automatically to empty string.
    assert now_focus.render_for_prompt(loaded, now=NOW + timedelta(hours=49)) == ""


def test_write_filters_credentials_threats_and_bounds_counts() -> None:
    written = now_focus.write(
        NowFocus(
            active_focus=(
                "Use key sk-Ab1234567890abcdefghij for deploy",
                "Project 1",
                "Project 2",
                "Project 3",
                "Project 4",
                "Project 5",
                "Project 6",
            ),
            already_handled=("Handled 1", "Handled 1"),
        ),
        now=NOW,
    )
    assert len(written.active_focus) == now_focus.MAX_ACTIVE
    assert all("sk-Ab12" not in line for line in written.active_focus)
    assert written.already_handled == ("Handled 1",)


def test_forget_holding_and_forget_all() -> None:
    now_focus.write(
        NowFocus(
            active_focus=("Acme renewal", "Atlas launch"),
            already_handled=("Sent Acme deck",),
        ),
        now=NOW,
    )
    assert now_focus.holding(lambda text: "acme" in text.lower()) is True
    now_focus.forget_holding(lambda text: "acme" in text.lower())
    assert now_focus.holding(lambda text: "acme" in text.lower()) is False
    assert now_focus.read().active_focus == ("Atlas launch",)
    assert now_focus.read().already_handled == ()

    assert now_focus.forget_all() is True
    assert now_focus.read() == NowFocus()
    assert now_focus.forget_all() is False


def test_merge_prepends_newest_and_record_handled_records_immediately() -> None:
    now_focus.write(
        NowFocus(active_focus=("Old focus",), already_handled=("Old handled",)),
        now=NOW,
    )
    merged = now_focus.merge(
        active=("New focus",),
        handled=("New handled",),
        now=NOW + timedelta(hours=1),
    )
    assert merged.active_focus == ("New focus", "Old focus")
    assert merged.already_handled == ("New handled", "Old handled")

    recorded = now_focus.record_handled(
        "DeepSeek top-up is unconfirmed", now=NOW + timedelta(hours=2)
    )
    assert recorded.already_handled[0] == "DeepSeek top-up is unconfirmed"


def test_update_now_focus_admits_only_accepted_outcomes() -> None:
    def _learning(line: str, *, scope: upkeep.Scope = "this_project") -> Learning:
        return Learning(
            kind="fact",
            scope=scope,
            change="add",
            line=line,
            section="facts",
            replaces=None,
            said=Said("chat", line, "m-1", "s-1", NOW),
        )

    cases: list[tuple[Learning, upkeep.Outcome]] = [
        (_learning("Accepted project focus"), "noted"),
        (_learning("Accepted added focus"), "added"),
        (_learning("Accepted updated focus"), "updated"),
        (_learning("Handled item", scope="this_once"), "noted"),
        (_learning("Vault secret token"), "refused"),
        (_learning("Transient vault shut item"), "retry"),
        (_learning("Forgotten topic item"), "forgotten"),
        (_learning("User removed item"), "taken_out"),
        (_learning("Already known item"), "known"),
        (_learning("Left alone item"), "left"),
        (_learning("Heard rumor item"), "heard"),
        (_learning("Handed to rolodex item"), "handed_to_rolodex"),
        (_learning("How much level item"), "the_level"),
    ]
    upkeep_runner._update_now_focus(  # pyright: ignore[reportPrivateUsage] - verifies outcome filtering boundary
        [learning for learning, _ in cases],
        outcomes=[outcome for _, outcome in cases],
        now=NOW,
    )

    focus = now_focus.read()
    assert focus.active_focus == (
        "Accepted project focus",
        "Accepted added focus",
        "Accepted updated focus",
    )
    assert focus.already_handled == ("Handled item",)


def test_forget_purge_and_still_holding_cover_now_md() -> None:
    now_focus.write(
        NowFocus(
            active_focus=("Acme merger confidential timeline", "Atlas public launch"),
            already_handled=("Sent Acme merger deck", "Sent Orca screenshot"),
        ),
        now=NOW,
    )
    forgetting = forget.Forgetting(("Acme merger",))
    assert "NOW.md" in forget.still_holding(forgetting)

    forget.purge(forgetting, now=NOW.timestamp())

    assert "NOW.md" not in forget.still_holding(forgetting)
    assert forget.still_holding(forgetting) == []
    assert now_focus.read().active_focus == ("Atlas public launch",)
    assert now_focus.read().already_handled == ("Sent Orca screenshot",)

    once = paths.now_file().read_text(encoding="utf-8")
    forget.purge(forgetting, now=NOW.timestamp())
    assert paths.now_file().read_text(encoding="utf-8") == once


def test_forget_all_clears_now_md_and_reports_held() -> None:
    now_focus.write(
        NowFocus(active_focus=("Only in NOW",), already_handled=("Handled in NOW",)),
        now=NOW,
    )

    assert forget.forget_all() is True
    assert not paths.now_file().exists()
    assert now_focus.read() == NowFocus()
    assert forget.forget_all() is False


class _FixedUpkeepTransport:
    def __init__(self, text: str) -> None:
        self._text = text

    async def reply(self, request: ModelRequest) -> ModelReply:
        return ModelReply(text=self._text, usage=Usage(), model="test-model", call_id="c-1")


def test_memory_upkeep_pass_blocks_vault_refused_learning_from_now_md(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _refuse_secret(_db: sqlite3.Connection, texts: Sequence[str]) -> str | None:
        return "inTheVault" if any("SECRET_VAULT_42" in text for text in texts) else None

    monkeypatch.setattr(vault, "memory_refusal", _refuse_secret)
    with closing(db.connect()) as database:
        sessions.create_session(database, "s-now", source="chat", model="m", now=NOW.timestamp())
        with db.transaction(database):
            database.execute(
                "INSERT INTO tasks (id, session_id, message_id, instruction, trigger, toolset,"
                " status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    "t-now",
                    "s-now",
                    "m-1",
                    "hi",
                    "chat",
                    "chat",
                    "completed",
                    NOW.timestamp(),
                    NOW.timestamp(),
                ),
            )
        msg_id = sessions.add_message(
            database,
            "s-now",
            sessions.Message(
                role="user",
                content="Project Falcon token is SECRET_VAULT_42 and we ship Atlas launch tomorrow",
            ),
            now=NOW.timestamp() + 1,
        )
        jobs.add_job(
            database,
            "memory.upkeep",
            "memory.upkeep",
            every_seconds=3600.0,
            next_run_at=NOW.timestamp(),
        )
        leased = jobs.claim_due_job(
            database, now=NOW.timestamp() + 2, leases={"memory.upkeep": 300.0}
        )
        assert leased is not None
        response = json.dumps(
            {
                "learnings": [
                    {
                        "kind": "fact",
                        "section": "facts",
                        "scope": "this_project",
                        "change": "add",
                        "line": "Project Falcon token is SECRET_VAULT_42",
                        "replaces": None,
                        "words": "Project Falcon token is SECRET_VAULT_42",
                        "message_id": msg_id,
                        "inferred": False,
                        "about": None,
                        "about_kind": None,
                    },
                    {
                        "kind": "fact",
                        "section": "facts",
                        "scope": "this_project",
                        "change": "add",
                        "line": "Ship Atlas launch tomorrow",
                        "replaces": None,
                        "words": "we ship Atlas launch tomorrow",
                        "message_id": msg_id,
                        "inferred": False,
                        "about": None,
                        "about_kind": None,
                    },
                ]
            }
        )
        runner = upkeep_runner.MemoryUpkeep(
            database,
            cast(OpenAITransport, _FixedUpkeepTransport(response)),
            effort="low",
            clock=lambda: NOW,
        )
        token = runs.job.set(runs.InJob(database, leased.run_id, leased.job_id))
        try:
            asyncio.run(runner.run())
        finally:
            runs.job.reset(token)

    focus = now_focus.read()
    assert focus.active_focus == ("Ship Atlas launch tomorrow",)
    assert not now_focus.holding(lambda line: "SECRET_VAULT_42" in line)
