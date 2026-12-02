"""A profile's kept changes, in every shape the release before left them, upgrade to the one stage
each was in: pending, waiting, held, started, or dropped; a change that started work and was then
stamped as dropped (a cancel that reached it, which no longer can) started work
(.scratch/state-machines/issues/16-wake-ups-and-waits.md)."""

import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from atlas.store.db import MIGRATIONS, migrate, open_database

UPGRADE = "202611101600_wake_ups_have_one_stage.sql"

# Each shape as (admitted, task, closed_reason, waiting_reason, held_owners), and its stage.
SHAPES = {
    "kept": ((0, None, None, None, None), "pending"),
    "queue-full": ((0, None, None, "the task queue is full", None), "waiting"),
    "paused-routine": (
        (0, None, None, "the routine watching it is paused", '[{"routine_id":"r","revision":2}]'),
        "held",
    ),
    "started": ((1, "task-1", None, None, None), "admitted"),
    "started-then-stamped": ((1, "task-2", "Atlas's own send", None, None), "admitted"),
    "started-task-gone": ((1, None, None, None, None), "admitted"),
    "dropped": ((1, None, "Nothing in it needs Atlas.", None, None), "cancelled"),
}


@pytest.mark.no_database
def test_every_kept_change_upgrades_to_the_stage_its_columns_said(tmp_path: Path) -> None:
    before = tmp_path / "before-stages"
    before.mkdir()
    for migration in MIGRATIONS.glob("*.sql"):
        if migration.name < UPGRADE:
            shutil.copy(migration, before)
    shutil.copy(MIGRATIONS / "batches.json", before)
    with closing(open_database()) as database:
        migrate(database, before)
        _keep_every_shape(database)

        assert migrate(database)[0] == UPGRADE

        stages = dict(database.execute("SELECT resource, stage FROM proactive_observations"))
        assert stages == {resource: stage for resource, (_, stage) in SHAPES.items()}


def _keep_every_shape(database: sqlite3.Connection) -> None:
    for task in ("task-1", "task-2"):
        database.execute(
            "INSERT INTO sessions(id,source,model,started_at,last_activity_at) "
            "VALUES(?,'job','model',1,1)",
            (task,),
        )
        database.execute(
            "INSERT INTO tasks(id,session_id,message_id,instruction,trigger,toolset,status,"
            "created_at,updated_at) VALUES(?,?,1,'Look.','event','proactive','running',1,1)",
            (task, task),
        )
    for resource, ((admitted, task, closed, waiting, held), _) in SHAPES.items():
        database.execute(
            "INSERT INTO proactive_observations(id,source,connection_id,resource,version,"
            "occurred_at,received_at,context_json,origin_kind,admitted,task_id,closed_reason,"
            "waiting_reason,waiting_since,held_owners) "
            "VALUES(?,'mail.changed','acme',?,'v1',1,1,'{}','event',?,?,?,?,?,?)",
            (resource, resource, admitted, task, closed, waiting, 1 if waiting else None, held),
        )
    database.commit()
