"""After the upgrade, a Round's start the release before left waiting for a run on its thread is let
go, saying why, since nothing tries it any more (docs/adr/2026-11-15-one-run-per-open-item.md); an
app's change waiting the same way stays waiting, for source admission to pick up again."""

import shutil
from contextlib import closing
from pathlib import Path

import pytest

from atlas.store import observations, round_wake_ups
from atlas.store.db import MIGRATIONS, migrate, open_database

UPGRADE = "202611151200_round_starts_no_longer_wait.sql"
# Why the release before kept a change waiting on its thread.
_OLD_WAIT = "a run on its thread is still working"


def _before(tmp_path: Path) -> Path:
    before = tmp_path / "before"
    before.mkdir()
    for migration in MIGRATIONS.glob("*.sql"):
        if migration.name < UPGRADE:
            shutil.copy(migration, before)
    return before


def _waiting(source: observations.ObservationSource, version: str) -> observations.Observation:
    return observations.Observation(
        source, "acme-mail", "thread-1", version, 1.0, {"item": "item-1"}, "round"
    )


@pytest.mark.no_database
def test_a_round_start_left_waiting_on_its_thread_is_let_go_and_an_apps_change_waits_on(
    tmp_path: Path,
) -> None:
    with closing(open_database()) as database:
        migrate(database, _before(tmp_path))
        start = _waiting(round_wake_ups.SOURCE, "round-task:item-1")
        change = _waiting("mail.changed", "message-2")
        for found in (start, change):
            observations.receive(database, found, 1.0)
            observations.waiting(database, found, why=_OLD_WAIT, now=2.0)

        migrate(database)
        let_go = database.execute(
            "SELECT stage,closed_reason,waiting_reason FROM proactive_observations WHERE source=?",
            (round_wake_ups.SOURCE,),
        ).fetchone()
        kept = database.execute(
            "SELECT stage,waiting_reason FROM proactive_observations WHERE source='mail.changed'"
        ).fetchone()

    assert let_go[0] == "cancelled" and "a later round can start it again" in let_go[1]
    assert let_go[2] is None
    assert tuple(kept) == ("waiting", _OLD_WAIT)
