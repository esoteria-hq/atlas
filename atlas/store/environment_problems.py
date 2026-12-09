"""Structured, secret-free environment or tool problems reported by unattended runs: kept 90 days,
deduplicated over a one-hour window, cleared by Forget everything, and surfaced in run metrics and
`atlas trace proactive`."""

import hashlib
import re
import sqlite3
from dataclasses import dataclass
from typing import Literal

from atlas.store.db import transaction
from atlas.store.forgetting import Phase, Step
from atlas.text_security import redact_log

KEEP_DAYS = 90
DEDUP_WINDOW_SECONDS = 3600.0
MAX_SUMMARY_CHARS = 500
MAX_TOOL_NAME_CHARS = 120

type Category = Literal[
    "broken_tool",
    "missing_capability",
    "auth_expired",
    "stale_schema",
    "environment_unavailable",
    "other",
]

CATEGORIES: tuple[Category, ...] = (
    "broken_tool",
    "missing_capability",
    "auth_expired",
    "stale_schema",
    "environment_unavailable",
    "other",
)

_WHITESPACE = re.compile(r"\s+")


@dataclass(frozen=True)
class ProblemReport:
    category: Category
    summary: str
    tool_name: str = ""
    run_id: str | None = None
    task_id: str | None = None
    toolset: str = ""


@dataclass(frozen=True)
class EnvironmentProblem:
    id: int
    run_id: str | None
    task_id: str | None
    toolset: str
    category: Category
    tool_name: str
    summary: str
    fingerprint: str
    first_reported_at: float
    last_reported_at: float
    occurrences: int


@dataclass(frozen=True)
class Recorded:
    id: int
    deduplicated: bool
    occurrences: int
    summary: str
    tool_name: str


def _clean_summary(summary: str) -> str:
    """Scrub credentials and collapse whitespace into one bounded secret-free line."""
    collapsed = _WHITESPACE.sub(" ", redact_log(summary)).strip()
    return collapsed[:MAX_SUMMARY_CHARS]


def _clean_tool_name(tool_name: str) -> str:
    """Scrub and trim an optional tool or integration name."""
    collapsed = _WHITESPACE.sub(" ", redact_log(tool_name)).strip()
    return collapsed[:MAX_TOOL_NAME_CHARS]


def _fingerprint_of(category: Category, tool_name: str, summary: str) -> str:
    """Stable digest for deduplicating identical environment problems across runs."""
    normalized = f"{category}\n{tool_name.lower()}\n{summary.lower()}"
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def record(database: sqlite3.Connection, report: ProblemReport, *, now: float) -> Recorded:
    """Record a secret-free environment problem, deduplicating repeats within the last hour."""
    summary = _clean_summary(report.summary)
    tool_name = _clean_tool_name(report.tool_name)
    fingerprint = _fingerprint_of(report.category, tool_name, summary)
    cutoff = now - DEDUP_WINDOW_SECONDS
    with transaction(database):
        existing = database.execute(
            "SELECT id, occurrences FROM environment_problems"
            " WHERE fingerprint = ? AND last_reported_at >= ?"
            " ORDER BY last_reported_at DESC, id DESC LIMIT 1",
            (fingerprint, cutoff),
        ).fetchone()
        if existing is not None:
            problem_id = int(existing[0])
            occurrences = int(existing[1]) + 1
            database.execute(
                "UPDATE environment_problems"
                " SET last_reported_at = ?, occurrences = ?, run_id = COALESCE(?, run_id),"
                " task_id = COALESCE(?, task_id)"
                " WHERE id = ?",
                (now, occurrences, report.run_id, report.task_id, problem_id),
            )
            return Recorded(
                id=problem_id,
                deduplicated=True,
                occurrences=occurrences,
                summary=summary,
                tool_name=tool_name,
            )
        cursor = database.execute(
            "INSERT INTO environment_problems"
            " (run_id, task_id, toolset, category, tool_name, summary, fingerprint,"
            " first_reported_at, last_reported_at, occurrences)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1)",
            (
                report.run_id,
                report.task_id,
                report.toolset,
                report.category,
                tool_name,
                summary,
                fingerprint,
                now,
                now,
            ),
        )
        return Recorded(
            id=int(cursor.lastrowid or 0),
            deduplicated=False,
            occurrences=1,
            summary=summary,
            tool_name=tool_name,
        )


def listed(
    database: sqlite3.Connection,
    *,
    since: float = 0,
    category: Category | None = None,
    limit: int = 200,
) -> list[EnvironmentProblem]:
    """Recorded environment problems active since `since`, newest first."""
    where = "last_reported_at >= ?"
    params: list[object] = [since]
    if category is not None:
        where += " AND category = ?"
        params.append(category)
    params.append(limit)
    rows = database.execute(
        "SELECT id, run_id, task_id, toolset, category, tool_name, summary, fingerprint,"
        f" first_reported_at, last_reported_at, occurrences FROM environment_problems WHERE {where}"
        " ORDER BY last_reported_at DESC, id DESC LIMIT ?",
        tuple(params),
    ).fetchall()
    return [EnvironmentProblem(*row) for row in rows]


def count(database: sqlite3.Connection, *, since: float, until: float) -> int:
    """How many distinct environment problems were first reported in [since, until)."""
    (total,) = database.execute(
        "SELECT count(*) FROM environment_problems"
        " WHERE first_reported_at >= ? AND first_reported_at < ?",
        (since, until),
    ).fetchone()
    return int(total)


def prune(database: sqlite3.Connection, *, now: float) -> None:
    """Drop environment problems older than `KEEP_DAYS`."""
    with transaction(database):
        database.execute(
            "DELETE FROM environment_problems WHERE last_reported_at < ?",
            (now - KEEP_DAYS * 86400,),
        )


def forget_all(database: sqlite3.Connection) -> None:
    """Clear every environment problem record for Forget everything."""
    with transaction(database):
        database.execute("DELETE FROM environment_problems")


FORGETTING = (
    Step(
        "Environment problems",
        Phase.AFTER_EVERY_RUN,
        lambda forgetting: forget_all(forgetting.database),
    ),
)
