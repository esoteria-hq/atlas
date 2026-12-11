"""Which tools act on the cloud computer, and receipts of the calls Auto Review checks as they
run, each kept once it ran with what let it go."""

import sqlite3
import uuid
from dataclasses import dataclass
from typing import Literal, cast

from atlas.browser_state import cloud_computer_tools
from atlas.store.db import transaction
from atlas.tool_names import current_name

type ReviewedBy = Literal["auto_review", "rule", "yes", "allowed_once"]

COMMAND_TOOLS = frozenset({"Shell", "RunSkillHelper"})
DELETE_TOOL = "DeleteFile"
CLOUD_FILE_TOOLS = frozenset({DELETE_TOOL, "WriteFile"})


def on_the_cloud_computer(tool: str) -> bool:
    """Whether calls of `tool` act on the cloud computer; an old tool name reads as the tool's
    name now."""
    tool = current_name(tool)
    return tool in cloud_computer_tools() or tool in COMMAND_TOOLS or tool in CLOUD_FILE_TOOLS


@dataclass(frozen=True)
class LetGo:
    """What let a call go; `rule` is the user's sentence, as saved, for a rule, else None."""

    by: ReviewedBy
    rule: str | None = None


@dataclass(frozen=True)
class ReviewedCall:
    id: str
    session_id: str
    task_id: str
    tool: str
    about: str | None
    url: str | None
    let_go: LetGo
    created_at: float


def record(
    database: sqlite3.Connection,
    *,
    session_id: str,
    task_id: str,
    tool: str,
    about: str | None,
    url: str | None,
    let_go: LetGo,
    now: float,
) -> None:
    with transaction(database):
        database.execute(
            "INSERT INTO reviewed_calls (id, session_id, task_id, tool, about, url, allowed_by,"
            " allowed_rule, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                uuid.uuid4().hex,
                session_id,
                task_id,
                tool,
                about,
                url,
                let_go.by,
                let_go.rule,
                now,
            ),
        )


def last_url(database: sqlite3.Connection, task_ids: list[str]) -> str | None:
    """The page the latest of these tasks' reviewed calls was on; None when none had one."""
    if not task_ids:
        return None
    marks = ",".join("?" * len(task_ids))
    row = database.execute(
        f"SELECT url FROM reviewed_calls WHERE task_id IN ({marks}) AND url IS NOT NULL"
        " ORDER BY created_at DESC, rowid DESC LIMIT 1",
        task_ids,
    ).fetchone()
    return row[0] if row else None


def every(database: sqlite3.Connection) -> list[ReviewedCall]:
    """Every receipt, oldest first."""
    return [
        ReviewedCall(
            call_id,
            session_id,
            task_id,
            tool,
            about,
            url,
            LetGo(cast(ReviewedBy, by), rule),
            created_at,
        )
        for call_id, session_id, task_id, tool, about, url, by, rule, created_at in (
            database.execute(
                "SELECT id, session_id, task_id, tool, about, url, allowed_by, allowed_rule,"
                " created_at FROM reviewed_calls ORDER BY created_at, rowid"
            )
        )
    ]
