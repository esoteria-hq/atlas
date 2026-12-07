"""Puts what the Trail reads into the store as Atlas's own work would leave it."""

import sqlite3
import uuid
from typing import Any

from atlas.memory import log
from atlas.store import action_reviews, approvals, card_worth, rolodex_readings, tasks
from atlas.store.db import transaction
from atlas.store.sessions import create_session, set_title
from atlas.store.worth import Worth
from tests.api.rolodex_page_seeds import page

type Json = dict[str, Any]


def chat(
    database: sqlite3.Connection, title: str | None, *, now: float, source: Any = "chat"
) -> str:
    session_id = uuid.uuid4().hex
    create_session(database, session_id, source=source, model="test", now=now)
    if title:
        set_title(database, session_id, title, source="rep")
    return session_id


def ran(
    database: sqlite3.Connection,
    session_id: str,
    instruction: str,
    *,
    now: float,
    result: str = "",
    status: tasks.TaskStatus = "completed",
    trigger: str = "chat",
    held_until: float | None = None,
) -> tasks.Task:
    """A task the session ran, finished `status` at `now`; one left running holds its lease until
    `held_until`, so the engine's clock never finds it lost."""
    with transaction(database):
        task = tasks.begin(
            database,
            session_id=session_id,
            message_id=0,
            instruction=instruction,
            trigger=trigger,
            toolset=trigger,
            owner="test",
            now=now,
        )
        if held_until is not None:
            database.execute("UPDATE tasks SET lease_until=? WHERE id=?", (held_until, task.id))
    if status not in ("running", "ready"):
        tasks.finish(database, task, status, now=now, result=result)
    return task


def decided(
    database: sqlite3.Connection,
    session_id: str,
    kind: approvals.CardKind,
    payload: Json,
    *,
    now: float,
    status: str = "sent",
    task: tasks.Task | None = None,
    worth: Worth | None = None,
    problem: str | None = None,
    link: str | None = None,
) -> str:
    """A card the session proposed and the user decided by click at `now`; how it ended, and
    where what it did can be seen (`link`)."""
    card = approvals.create_card(
        database,
        session_id=session_id,
        tool_call_id=uuid.uuid4().hex,
        connection_id=None,
        account="dana@northwind.io",
        kind=kind,
        payload=payload,
        summary=f"{kind} card",
        now=now,
    )
    if task is not None:
        action_reviews.bind(database, card.id, task)
    if worth is not None:
        card_worth.keep(database, card.id, worth, now=now)
    if status == "dismissed":
        approvals.dismiss(database, card.id, now=now, by="pressed")
        return card.id
    approvals.start_sending(database, card.id, payload, now=now, by="pressed")
    if status != "sending":
        approvals.finish(database, card.id, status, problem=problem, result_link=link)  # pyright: ignore[reportArgumentType] - the helper takes the Literal's values as plain strings
    return card.id


def routine(database: sqlite3.Connection, name: str, *, now: float) -> str:
    routine_id = uuid.uuid4().hex
    database.execute(
        "INSERT INTO routines (id, name, instruction, schedule, timezone, created_at)"
        " VALUES (?, ?, ?, '0 9 * * 5', 'UTC', ?)",
        (routine_id, name, f"Run {name}", now),
    )
    database.commit()
    return routine_id


def routine_run(
    database: sqlite3.Connection,
    routine_id: str,
    *,
    now: float,
    result: str,
    status: Any = "completed",
) -> tasks.Task:
    session_id = chat(database, None, now=now, source="job")
    task = ran(database, session_id, "Run it", now=now, result=result, status=status, trigger="job")
    database.execute(
        "INSERT INTO routine_runs (routine_id, task_id, scheduled_at, occurrence)"
        " VALUES (?, ?, ?, ?)",
        (routine_id, task.id, now, str(now)),
    )
    database.commit()
    return task


def brief(
    database: sqlite3.Connection,
    title: str,
    *,
    now: float,
    body: str,
    status: Any = "completed",
    held_until: float | None = None,
) -> str:
    session_id = chat(database, None, now=now, source="job")
    task = ran(
        database,
        session_id,
        "Brief",
        now=now,
        result=body,
        status=status,
        trigger="job",
        held_until=held_until,
    )
    brief_id = uuid.uuid4().hex
    database.execute(
        "INSERT INTO briefs (id, kind, occurrence, for_date, title, created_at, task_id, skill_id,"
        " skill_version, body) VALUES (?, 'morning', ?, '2026-10-13', ?, ?, ?, 'morning', '1', ?)",
        (brief_id, brief_id, title, now, task.id, body),
    )
    database.commit()
    return brief_id


def published(
    database: sqlite3.Connection, session_id: str, name: str, *, now: float, kind: str = "pdf"
) -> str:
    file_id = uuid.uuid4().hex
    database.execute(
        "INSERT INTO published_files (id, task_id, session_id, name, kind, media_type, size,"
        " digest, created_at) VALUES (?, 'task', ?, ?, ?, 'application/pdf', 10, 'd', ?)",
        (file_id, session_id, name, kind, now),
    )
    database.commit()
    return file_id


def readings(database: sqlite3.Connection, *went_well: bool, day: str, at: float) -> None:
    """The Rolodex's readings begun on the user's `day`, ending a minute apart from `at`: each one
    that went well (True) or failed (False)."""
    session_id = chat(database, None, now=at, source="job")
    for n, well in enumerate(went_well):
        task = ran(
            database,
            session_id,
            "Read what's new into the Rolodex",
            now=at + 60 * n,
            status="completed" if well else "failed",
            trigger="job",
        )
        rolodex_readings.record(
            database, "nightly", task.id, day=day, now=at + 60 * n, mac_on_line=False
        )


def on_the_rolodex(name: str, email: str) -> str:
    """Someone with a page in the Rolodex, as Atlas's reading wrote it; the page's path."""
    path = "people/" + name.lower().replace(" ", "-") + ".md"
    page(path, name=name, handles=[email])
    return path


def remembered(text: str, *, session_id: str | None, at: float) -> None:
    log.append("user", [("add", text, None)], at=at, session_id=session_id)
