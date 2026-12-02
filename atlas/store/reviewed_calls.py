"""Which tools act on the cloud computer (`on_the_cloud_computer`: the browser's and the screen's,
`browser_state.cloud_computer_tools`, and `COMMAND_TOOLS`, `DELETE_TOOL`), and receipts of the
calls Auto Review checks as they run (each declares `AsItRuns` where it registers: actions and
commands on the cloud computer, Subagent launches and steers, routine and skill saves, routines
resumed or run now), each kept once it ran with what let it go: Auto Review, one of the user's
Allow automatically rules, the user's Allow on its own Auto Review card (`yes`), or their Allow
once on a call of its kind earlier in the turn (`allowed_once`)
(.scratch/approvals-auto-review/issues/07). What Atlas did reads them through `trail_reviewed`. A
call that never ran has none."""

import sqlite3
import uuid
from dataclasses import dataclass
from typing import Literal, cast

from atlas.browser_state import cloud_computer_tools
from atlas.store.db import transaction
from atlas.tool_names import current_name

type ReviewedBy = Literal["auto_review", "rule", "yes", "allowed_once"]

# The tools that run commands on the cloud computer, Grok's Shell (its `isolated_box` surface): a
# command, a skill's helper.
COMMAND_TOOLS = frozenset({"Shell", "RunSkillHelper"})
# The tool that moves a file or folder on the cloud computer to its trash.
DELETE_TOOL = "DeleteFile"


def on_the_cloud_computer(tool: str) -> bool:
    """Whether calls of `tool` act on the cloud computer: its browser, its apps, its commands,
    a delete there. A receipt kept before its tool was renamed reads by the tool's name now."""
    tool = current_name(tool)
    return tool in cloud_computer_tools() or tool in COMMAND_TOOLS or tool == DELETE_TOOL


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
