"""Routines saved before a routine was four fields are converted when the engine migrates: their
timing, app event or watched page becomes the trigger, a goal's deadline its end date, and what
the removed settings carried that a run still needs goes, whole, into the instruction it runs by
until it is next saved. Only expanding: the instruction and proposals the release before reads
stay as they were."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest

from atlas.store import routines
from atlas.store.db import MIGRATIONS, migrate, open_database

ADDED = "202610291300_a_routine_is_four_fields.sql"
NOW = 1_800_000_000.0
TEAM = "6c8f3a54-6b6c-4b8e-9d55-2d2b1f0a7c11"


@pytest.fixture
def before(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    """A database migrated up to the change, as an engine before it left one."""
    old = tmp_path / "old-migrations"
    old.mkdir()
    for source in MIGRATIONS.iterdir():
        if source.is_file() and (source.suffix != ".sql" or source.name < ADDED):
            (old / source.name).write_bytes(source.read_bytes())
    with closing(open_database()) as database:
        migrate(database, old)
        yield database


def _legacy(
    database: sqlite3.Connection,
    identity: str,
    *,
    schedule: str | None = None,
    next_at: float | None = None,
    requirements: dict[str, object] | None = None,
    monitoring: dict[str, object] | None = None,
    workflow: dict[str, object] | None = None,
    delivery: str = "deliverable",
) -> None:
    database.execute(
        "INSERT INTO routines(id,name,instruction,schedule,timezone,enabled,next_at,created_at,"
        "requirements_json,monitoring_json,workflow_json,delivery,follows_rep) "
        "VALUES(?,?,?,?,?,1,?,?,?,?,?,?,1)",
        (
            identity,
            identity.title(),
            "Do the " + identity + " work.",
            schedule,
            "UTC",
            next_at,
            NOW,
            json.dumps(requirements or {}),
            json.dumps(monitoring),
            json.dumps(workflow),
            delivery,
        ),
    )


def _as_the_release_before_reads(database: sqlite3.Connection, identity: str) -> str:
    return str(
        database.execute("SELECT instruction FROM routines WHERE id=?", (identity,)).fetchone()[0]
    )


def _converted(database: sqlite3.Connection, identity: str) -> routines.Routine:
    database.commit()
    assert migrate(database)[0] == ADDED
    found = routines.find(database, identity)
    assert found is not None
    return found


@pytest.mark.no_database
def test_a_watch_becomes_a_schedule_that_watches_its_page_and_says_what_matters(
    before: sqlite3.Connection,
) -> None:
    _legacy(
        before,
        "watch",
        schedule="0 * * * *",
        next_at=NOW + 60,
        requirements={"research_poll_seconds": 1800},
        monitoring={"attention": "Price cuts", "url": "https://acme.com/pricing"},
        delivery="updates",
    )

    routine = _converted(before, "watch")

    assert routines.trigger(routine) == {
        "kind": "schedule",
        "cron": "0 * * * *",
        "timezone": None,
        "watches": [{"kind": "page", "url": "https://acme.com/pricing"}],
        "research_poll_seconds": 1800,
    }
    assert routine.instruction == (
        "Do the watch work.\nReport only changes that match: Price cuts When nothing that "
        "matches changed, finish quietly."
    )
    assert _as_the_release_before_reads(before, "watch") == "Do the watch work."


@pytest.mark.no_database
def test_a_recipe_and_a_reminder_go_into_the_instruction(before: sqlite3.Connection) -> None:
    _legacy(
        before,
        "recipe",
        schedule="0 9 * * 1",
        next_at=NOW + 60,
        workflow={
            "source_task_id": "t1",
            "fresh_inputs": "Last week's deals",
            "output_format": "A table",
        },
        delivery="reminder",
    )

    routine = _converted(before, "recipe")

    assert routine.instruction == (
        "Do the recipe work.\nEach run, gather fresh: Last week's deals\nPresent it as: A table"
        "\nAlways remind the user when this runs."
    )


@pytest.mark.no_database
def test_an_event_selector_becomes_the_app_event_that_starts_it(
    before: sqlite3.Connection,
) -> None:
    selector = {
        "source": "slack.thread",
        "connection_id": "slack-1",
        "resource": "C0DEAL:1.0",
        "event_kinds": ["message"],
        "goal": None,
    }
    _legacy(
        before,
        "event",
        requirements={"connection_ids": ["slack-1"], "event_selectors": [selector]},
    )

    routine = _converted(before, "event")

    assert routines.trigger(routine) == {
        "kind": "event",
        "source": "slack.thread",
        "connection_id": "slack-1",
        "resource": "C0DEAL:1.0",
        "event_kinds": ["message"],
    }
    assert routine.instruction == "Do the event work."


@pytest.mark.no_database
def test_a_linear_team_and_a_webhook_become_their_app_events(before: sqlite3.Connection) -> None:
    before.execute(
        "INSERT INTO connections(id,provider,address,account_key,name,scopes,state,connected_at) "
        "VALUES('linear-1','linear','acme','acme','Acme','[]','connected',?)",
        (NOW,),
    )
    _legacy(
        before,
        "linear",
        requirements={
            "connection_ids": ["linear-1"],
            "sources": ["linear.issue:" + TEAM + ":create,update"],
        },
    )
    _legacy(before, "webhook", requirements={"sources": ["custom.webhook"]})

    linear = _converted(before, "linear")
    webhook = routines.find(before, "webhook")

    assert routines.trigger(linear) == {
        "kind": "event",
        "source": "linear.issue",
        "connection_id": "linear-1",
        "resource": TEAM,
        "event_kinds": ["create", "update"],
    }
    assert webhook is not None
    assert routines.trigger(webhook) == {"kind": "event", "source": "custom.webhook"}


@pytest.mark.no_database
def test_a_goals_deadline_becomes_its_end_date_and_its_finish_goes_into_the_instruction(
    before: sqlite3.Connection,
) -> None:
    _legacy(
        before,
        "goal",
        next_at=NOW + 60,
        requirements={"linkedin_public": [{"tool": "linkedin_company", "slug": "acme"}]},
    )
    before.execute(
        "INSERT INTO routine_automation(routine_id,subject,reason,goal,scope_json,match_key,"
        "completion_condition,until_at) VALUES('goal','s','r','g','{}','k','Invoice paid',?)",
        (NOW + 86400,),
    )

    routine = _converted(before, "goal")

    assert routines.trigger(routine) == {"kind": "once", "at": NOW + 60, "timezone": None}
    assert routine.ends_at == NOW + 86400
    assert routine.instruction == (
        "Do the goal work.\nFinished when: Invoice paid\nPublic LinkedIn reads: linkedin_company "
        "acme."
    )


@pytest.mark.no_database
def test_a_long_instruction_is_converted_whole_and_saving_it_again_runs_by_the_new_text(
    before: sqlite3.Connection,
) -> None:
    _legacy(
        before,
        "long",
        schedule="0 9 * * 1",
        next_at=NOW + 60,
        workflow={"fresh_inputs": "Last week's deals", "output_format": "A table"},
    )
    before.execute("UPDATE routines SET instruction=? WHERE id='long'", ("x" * 5990,))

    routine = _converted(before, "long")

    assert routine.instruction == (
        "x" * 5990 + "\nEach run, gather fresh: Last week's deals\nPresent it as: A table"
    )
    assert _as_the_release_before_reads(before, "long") == "x" * 5990
    routines.save(
        before,
        routine_id="long",
        name="Long",
        instruction="Review last week's deals as a table.",
        schedule="0 9 * * 1",
        timezone="UTC",
        enabled=True,
        next_at=NOW + 60,
        now=NOW,
        trigger_json=routine.trigger_json,
    )
    saved = routines.find(before, "long")
    assert saved is not None
    assert saved.instruction == "Review last week's deals as a table."


@pytest.mark.no_database
def test_a_waiting_proposal_is_left_as_the_release_before_reads_it(
    before: sqlite3.Connection,
) -> None:
    definition = json.dumps({"name": "Digest", "schedule": "0 9 * * 1", "requirements": {}})
    before.execute(
        "INSERT INTO routine_proposals(id,definition,next_at,state,created_at) "
        "VALUES('p1',?,?,'pending',?)",
        (definition, NOW + 60, NOW),
    )
    _legacy(before, "digest", schedule="0 9 * * 1", next_at=NOW + 60)

    _converted(before, "digest")

    assert before.execute(
        "SELECT definition,state FROM routine_proposals WHERE id='p1'"
    ).fetchone() == (definition, "pending")
