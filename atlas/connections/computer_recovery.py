"""Read current Profile authority for a held cloud computer; backups never grant authority."""

import sqlite3
from collections.abc import Callable
from datetime import datetime
from typing import Any

from atlas.integrations.cloud_computer import CloudComputer
from atlas.store import tasks
from atlas.store.lifecycles import TASKS


def bind_recovery(
    computer: CloudComputer | None, database: sqlite3.Connection, clock: Callable[[], datetime]
) -> None:
    if computer is None:
        return

    def current(identities: list[str]) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for identity in identities:
            task = tasks.find(database, identity)
            state = "deleted" if task is None else "retained"
            if task and (
                task.stop_requested or task.superseded or task.status in TASKS.group("not_done")
            ):
                state = "stopped"
            result.append(
                {
                    "task_id": identity,
                    "session_id": task.session_id if task else "",
                    "epoch": task.epoch if task else 0,
                    "state": state,
                    "active": bool(
                        task
                        and state == "retained"
                        and task.status == "running"
                        and task.owner
                        and task.lease_until > clock().timestamp()
                    ),
                }
            )
        return result

    computer.recovery_authority = current
