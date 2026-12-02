"""Routines saved before the routine rework are rewritten once into the four fields, by the
writing-routines skill with the side model, as the engine runs: through the normal save, keeping
when each runs, while built-in briefs, deleted routines and routines saved since are left alone."""

import json
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from atlas.api import brief_execution, routine_rewrites
from atlas.store import routines
from atlas.store.connections import save_connection
from atlas.store.db import MIGRATIONS, connect, migrate, open_database
from atlas.store.routine_rewrites import MOST_TRIES
from atlas.store.usage import calls_of
from tests.api.loop_passes import Passes
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, prompt_sent
from tests.fakes.side_calls import is_routine_rewrite_call
from tests.waits import until

pytestmark = pytest.mark.no_database

ADDED = "202610291800_routine_rewrites.sql"
NOW = 1_791_000_000.0
DIGEST = "Every Monday read my deals and tell me which moved"
WATCH = "Watch my inbox for replies from Kofi about the pilot"
GONE = "An old routine the user deleted"
FOLLOW_UP = "Every morning check whether Kofi replied about the pilot and nudge me if not"
# The side model never answers this one's rewrite (the fake refuses an unscripted call).
STUCK = "Every morning check the Acme renewal"


def _rewriting(old_instruction: str) -> Callable[[dict[str, Any]], bool]:
    def matches(body: dict[str, Any]) -> bool:
        return is_routine_rewrite_call(body) and old_instruction in str(body["input"])

    return matches


def _rewritten(**fields: object) -> str:
    """The rewrite's answer in the strict shape it asks for, `fields` over a schedule of nothing."""
    answer: dict[str, object] = {
        "name": "A routine",
        "instruction": "Do the work.",
        "schedule": None,
        "at": None,
        "timezone": None,
        "event": None,
        "ends_at": None,
    }
    return json.dumps({**answer, **fields})


@pytest.fixture
def saved_before_the_rework(tmp_path: Path, fake_openai: FakeOpenAI) -> Iterator[None]:
    """A profile migrated before routines were listed for rewriting: the built-in briefs, a weekly
    digest, a paused inbox watch on Maya's Gmail, a check the side model fails to rewrite and a
    deleted routine, the side model's rewrites scripted."""
    old = tmp_path / "old-migrations"
    old.mkdir()
    for source in MIGRATIONS.iterdir():
        if source.is_file() and source.name != ADDED:
            (old / source.name).write_bytes(source.read_bytes())
    with closing(open_database()) as database:
        migrate(database, old)
        brief_execution.ensure(database, 0)
        gmail = save_connection(
            database, provider="google", address="maya@northwind.io", name="Maya", scopes=(), now=0
        )
        _save(database, "digest", DIGEST, {"kind": "schedule", "cron": "0 9 * * 1"}, "0 9 * * 1")
        _save(
            database,
            "watch",
            WATCH,
            {"kind": "event", "source": "mail.changed", "connection_id": gmail.id},
            enabled=False,
        )
        _save(database, "stuck", STUCK, {"kind": "schedule", "cron": "0 7 * * *"}, "0 7 * * *")
        _save(database, "follow", FOLLOW_UP, {"kind": "schedule", "cron": "0 8 * * *"}, "0 8 * * *")
        _atlas_follows_up(database, "follow")
        _save(database, "gone", GONE, {"kind": "schedule", "cron": "0 8 * * *"}, "0 8 * * *")
        database.execute("UPDATE routines SET deleted=1 WHERE id='gone'")
    fake_openai.reply(
        _rewritten(
            name="Monday deal moves",
            instruction=(
                "Read my open deals and list each one that changed stage since last Monday.\n"
                "The list comes to me as this routine's result. When no deal moved, finish"
                " quietly without telling me."
            ),
            # Not the time the user saved: a rewrite never moves when a routine runs.
            schedule="0 7 * * *",
        ),
        when=_rewriting(DIGEST),
    )
    fake_openai.reply(
        _rewritten(
            name="Kofi's pilot replies",
            instruction=(
                "Tell me what Kofi says about the pilot when he replies.\n"
                "His reply's summary comes to me as this routine's result. When a message isn't"
                " his reply about the pilot, finish quietly without telling me."
            ),
            event={
                "source": "mail.changed",
                "connection_id": gmail.id,
                "resource": None,
                "event_kinds": [],
                "sent_by": ["kofi@acme.com"],
                "about": "The pilot",
            },
        ),
        when=_rewriting(WATCH),
    )
    fake_openai.reply(
        _rewritten(
            name="Kofi pilot nudge",
            instruction=(
                "Check whether Kofi replied about the pilot; if he hasn't, draft a nudge.\n"
                "The nudge comes to me as this routine's result. When he has replied, say so."
            ),
            schedule="0 8 * * *",
        ),
        when=_rewriting(FOLLOW_UP),
    )
    yield


def _atlas_follows_up(database: sqlite3.Connection, routine_id: str) -> None:
    """Make the routine Atlas's own follow-up of the user's pilot, ending only once Kofi
    replied."""
    database.execute(
        "INSERT INTO routine_automation(routine_id,subject,reason,goal,scope_json,match_key,"
        "completion_condition,state) VALUES(?,?,?,?,'{}','pilot',?,'active')",
        (
            routine_id,
            "Kofi's pilot reply",
            "The user asked Atlas to chase the pilot.",
            "Get Kofi's answer on the pilot",
            "Kofi replied about the pilot.",
        ),
    )
    database.execute(
        "INSERT INTO routine_origins(routine_id,creator_task_id,owner_task_id,dispatch_key,"
        "request,trigger,created_at) VALUES(?,'chat-task','chat-task','pilot:1',?,'chat',0)",
        (routine_id, "Chase Kofi about the pilot"),
    )


def _save(
    database: sqlite3.Connection,
    routine_id: str,
    instruction: str,
    trigger: dict[str, object],
    schedule: str | None = None,
    *,
    enabled: bool = True,
) -> None:
    routines.save(
        database,
        routine_id=routine_id,
        name=routine_id.title(),
        instruction=instruction,
        schedule=schedule,
        timezone="UTC",
        enabled=enabled,
        next_at=NOW if schedule else None,
        now=0,
        trigger_json=json.dumps(trigger),
    )


@pytest.fixture
def app_options(saved_before_the_rework: None, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The engine starts on the profile saved before the rework, looking for rewrites often."""
    monkeypatch.setattr(routine_rewrites, "LOOK_EVERY", 0.05)
    return {"run_briefs": False}


def _listed(rpc: Rpc) -> dict[str, dict[str, Any]]:
    return {r["id"]: r for r in rpc.call("routine.list", {"include_deleted": True})["routines"]}


def _rewrites(fake_openai: FakeOpenAI) -> list[dict[str, Any]]:
    return [body for body in fake_openai.side_requests if is_routine_rewrite_call(body)]


def test_a_routine_saved_before_the_rework_is_rewritten_into_the_four_fields_keeping_its_time(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    digest = until(lambda: (r := _listed(rpc)["digest"])["name"] == "Monday deal moves" and r)

    assert digest["instruction"].endswith(
        "The list comes to me as this routine's result. When no deal moved, finish quietly"
        " without telling me."
    )
    assert digest["trigger"] == {
        "kind": "schedule",
        "cron": "0 9 * * 1",
        "timezone": None,
        "watches": [],
        "research_poll_seconds": 900,
    }
    assert (digest["enabled"], digest["ends_at"], digest["revision"]) == (True, None, 2)
    # The model wrote it by the writing-routines skill, from the routine as it was saved.
    asked = next(body for body in _rewrites(fake_openai) if DIGEST in str(body["input"]))
    assert "End the saved instruction with a plain-words line" in prompt_sent(asked)
    # Its cost is the rewrite's own, apart from the Routines page's sentence reading.
    with closing(connect()) as database:
        assert calls_of(database, "routine_rewrite")
        assert calls_of(database, "routine_reading") == []


def test_an_app_event_keeps_its_app_and_account_and_takes_the_filters_its_words_named(
    rpc: Rpc,
) -> None:
    watch = until(lambda: (r := _listed(rpc)["watch"])["name"] == "Kofi's pilot replies" and r)

    assert watch["trigger"]["sent_by"] == ["kofi@acme.com"]
    assert watch["trigger"]["about"] == "The pilot"
    assert watch["trigger"]["source"] == "mail.changed"
    assert watch["enabled"] is False


def test_rewriting_again_changes_nothing_and_leaves_briefs_and_deleted_routines(
    rpc: Rpc, fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    def not_stuck(body: dict[str, Any]) -> bool:
        return is_routine_rewrite_call(body) and STUCK not in str(body["input"])

    def rewrites() -> int:
        return sum(not_stuck(body) for body in fake_openai.side_requests)

    briefs = {k: v for k, v in _listed(rpc).items() if k.startswith("brief:")}
    until(lambda: {_listed(rpc)[k]["revision"] for k in ("digest", "watch", "follow")} == {2})
    passes = Passes(monkeypatch, "atlas.api.routine_rewrites.rewrite_waiting")
    for _ in ("digest", "watch", "fresh"):
        fake_openai.reply(_rewritten(name="Rewritten twice"), when=not_stuck)
    # A routine saved now was written by the skill, so is never rewritten.
    fresh = rpc.call(
        "routine.save",
        {
            "name": "Fresh",
            "instruction": "Saved since. It comes to me. When nothing is new, stay quiet.",
            "trigger": {"kind": "schedule", "cron": "0 10 * * *"},
        },
    )["routine"]

    passes.wait()

    after = _listed(rpc)
    assert rewrites() == 3
    assert (after[fresh["id"]]["name"], after[fresh["id"]]["revision"]) == ("Fresh", 1)
    assert {k: after[k]["revision"] for k in ("digest", "watch")} == {"digest": 2, "watch": 2}
    assert (after["gone"]["instruction"], after["gone"]["revision"]) == (GONE, 1)
    assert {
        k: (v["instruction"], v["revision"]) for k, v in after.items() if k.startswith("brief:")
    } == {k: (v["instruction"], v["revision"]) for k, v in briefs.items()}
    assert briefs


def test_a_routine_whose_rewrite_keeps_failing_stays_as_it_was_and_is_tried_no_more(
    rpc: Rpc, fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    def tries() -> int:
        return sum(STUCK in str(body["input"]) for body in _rewrites(fake_openai))

    until(lambda: tries() == MOST_TRIES)
    passes = Passes(monkeypatch, "atlas.api.routine_rewrites.rewrite_waiting")

    passes.wait()

    stuck = _listed(rpc)["stuck"]
    assert tries() == MOST_TRIES
    assert (stuck["name"], stuck["instruction"], stuck["revision"]) == ("Stuck", STUCK, 1)


def test_atlas_s_own_follow_up_is_rewritten_and_stays_atlas_s_goal_with_its_ending(
    rpc: Rpc,
) -> None:
    follow = until(lambda: (r := _listed(rpc)["follow"])["name"] == "Kofi pilot nudge" and r)

    assert follow["instruction"].startswith("Check whether Kofi replied about the pilot")
    assert follow["instruction"].endswith("\nFinished when: Kofi replied about the pilot.")
    automation = follow["automation"]
    assert (automation["subject"], automation["goal"], automation["reason"]) == (
        "Kofi's pilot reply",
        "Get Kofi's answer on the pilot",
        "The user asked Atlas to chase the pilot.",
    )
    assert (automation["completion_condition"], automation["state"]) == (
        "Kofi replied about the pilot.",
        "active",
    )
    assert [origin["active"] for origin in automation["origins"]] == [True]
