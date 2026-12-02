"""Atomic YouTube quota admission per exclusive project, Pacific day and task family."""

import hashlib
import sqlite3
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

from atlas import config
from atlas.store import allowances, task_suspension, waits
from atlas.store.db import transaction


def reserve(
    database: sqlite3.Connection, project: str, bucket: str, now: float
) -> dict[str, object]:
    quota = config.youtube_quota(project)
    maximum = quota.search_day if bucket == "search" else quota.other_day
    day = datetime.fromtimestamp(now, ZoneInfo("America/Los_Angeles")).date().isoformat()
    scope = allowances.execution_allowance.get()
    task_id = scope.task_id if scope else None
    root_id = allowances.root_task(database, task_id).id if task_id else None
    refused = False
    with transaction(database):
        used = database.execute(
            "SELECT COALESCE(SUM(units),0) FROM youtube_quota_requests "
            "WHERE project=? AND quota_day=? AND bucket=?",
            (project, day, bucket),
        ).fetchone()[0]
        family = 0
        if root_id:
            family = database.execute(
                "WITH RECURSIVE children(id) AS (SELECT ? UNION ALL "
                "SELECT tasks.id FROM tasks JOIN children ON tasks.parent_id=children.id) "
                "SELECT COUNT(*) FROM youtube_quota_requests WHERE project=? AND task_id IN "
                "(SELECT id FROM children)",
                (root_id, project),
            ).fetchone()[0]
        if used + 1 > maximum or family + 1 > quota.task_requests:
            refused = True
            if task_id:
                task_suspension.suspend_family(database, task_id, waits.QUOTA, now=now)
        else:
            database.execute(
                "INSERT INTO youtube_quota_requests VALUES(?,?,?,?,?,1)",
                (uuid.uuid4().hex, project, task_id, day, bucket),
            )
    if refused:
        raise allowances.AllowanceExceeded(
            "YouTube project quota allowance reached. Check the console "
            "allocation or wait for the Pacific-day reset; extra quota requires "
            "Google's audit route."
        )
    return {
        "project": project,
        "bucket": bucket,
        "reserved_units": 1,
        "day": day,
        "used_units": used + 1,
        "allocated_units": maximum,
        "status": "conservative request count; provider has no per-read quota receipt",
    }


def bind_key(database: sqlite3.Connection, key: str, project: str) -> None:
    """A key keeps its project identity even when its connection is removed."""
    fingerprint = hashlib.sha256(key.encode()).hexdigest()
    existing = database.execute(
        "SELECT project FROM youtube_key_projects WHERE fingerprint=?", (fingerprint,)
    ).fetchone()
    if existing and existing[0] != project:
        raise ValueError(
            "This YouTube key is already bound to another project. Ask your "
            "operator to verify ownership."
        )
    database.execute(
        "INSERT OR IGNORE INTO youtube_key_projects(fingerprint,project) VALUES (?,?)",
        (fingerprint, project),
    )
