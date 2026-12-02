"""The memory upkeep and the skill review become jobs (`memory.upkeep`, `skill.review`) with the
profile's last check carried over: one that checked ten minutes before the upgrade runs neither
again until its every is up, its check recorded as the job's first run; one that never checked,
or whose check a crashed Forget everything left held, is due at once."""

import math
import shutil
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest

from atlas.store import jobs
from atlas.store.db import MIGRATIONS, migrate, open_database

UPGRADE = "202611061200_upkeep_jobs.sql"
HOUR, WEEK = 3600.0, 7 * 24 * 3600.0
NOW = 1_800_000_000.0


@pytest.fixture
def before_upgrade(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    """A profile's database as the release before left it."""
    before = tmp_path / "before-upkeep-jobs"
    before.mkdir()
    for migration in MIGRATIONS.glob("*.sql"):
        if migration.name < UPGRADE:
            shutil.copy(migration, before)
    with closing(open_database()) as database:
        migrate(database, before)
        yield database


def _checked(database: sqlite3.Connection, upkeep: float, review: float) -> None:
    database.execute("INSERT INTO memory_upkeep_checks (id, checked_at) VALUES (1, ?)", (upkeep,))
    database.execute("INSERT INTO skill_review_checks (id, checked_at) VALUES (1, ?)", (review,))
    database.commit()


def _runs(database: sqlite3.Connection, job_id: str) -> list[tuple[float, float | None, str]]:
    return [
        (run.started_at, run.finished_at, run.status)
        for run in jobs.job_runs(database)
        if run.job_id == job_id
    ]


@pytest.mark.no_database
def test_a_profile_that_checked_just_before_the_upgrade_runs_neither_again_until_its_every(
    before_upgrade: sqlite3.Connection,
) -> None:
    database = before_upgrade
    _checked(database, upkeep=NOW - 600, review=NOW - 2 * 24 * 3600)

    migrate(database)

    upkeep = jobs.find_job(database, "memory.upkeep")
    review = jobs.find_job(database, "skill.review")
    assert (upkeep.kind, upkeep.every_seconds, upkeep.next_run_at) == (
        "memory.upkeep",
        HOUR,
        NOW - 600 + HOUR,
    )
    assert (review.kind, review.every_seconds, review.next_run_at) == (
        "skill.review",
        WEEK,
        NOW - 2 * 24 * 3600 + WEEK,
    )
    assert _runs(database, "memory.upkeep") == [(NOW - 600, NOW - 600, "ok")]
    assert _runs(database, "skill.review") == [(NOW - 2 * 24 * 3600, NOW - 2 * 24 * 3600, "ok")]
    assert jobs.claim_due_job(database, now=NOW, leases={"memory.upkeep": 300}) is None


@pytest.mark.no_database
def test_a_profile_never_checked_or_left_held_by_a_crashed_forget_is_due_at_once(
    before_upgrade: sqlite3.Connection,
) -> None:
    database = before_upgrade
    database.execute("INSERT INTO memory_upkeep_checks (id, checked_at) VALUES (1, ?)", (math.inf,))
    database.commit()

    migrate(database)

    for job_id in ("memory.upkeep", "skill.review"):
        assert jobs.find_job(database, job_id).next_run_at <= NOW
        assert _runs(database, job_id) == []
    claimed = jobs.claim_due_job(database, now=NOW, leases={"memory.upkeep": 300})
    assert claimed is not None and claimed.job_id == "memory.upkeep"


@pytest.mark.no_database
def test_the_release_before_still_reads_its_own_tables_after_the_upgrade(
    before_upgrade: sqlite3.Connection,
) -> None:
    database = before_upgrade
    _checked(database, upkeep=NOW - 600, review=NOW - 600)

    migrate(database)

    assert database.execute("SELECT checked_at FROM memory_upkeep_checks").fetchall() == [
        (NOW - 600,)
    ]
    assert database.execute("SELECT checked_at FROM skill_review_checks").fetchall() == [
        (NOW - 600,)
    ]
