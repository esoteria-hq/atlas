"""Bounded workflow choices retain exact captured identities behind unique user-facing labels."""

import json
import sqlite3
from collections import Counter
from dataclasses import dataclass

from atlas.store import event_ownership, routines, tasks
from atlas.store.question_steps import ASK_USER_QUESTION

MORE = "Show more workflows"


@dataclass(frozen=True)
class Choice:
    label: str
    owner: event_ownership.Owner
    instruction: str


def choices(database: sqlite3.Connection, receipt: str) -> list[Choice]:
    found = [
        (owner, routine)
        for owner in event_ownership.owners(database, receipt)
        if (routine := routines.find(database, owner.routine_id))
    ]
    names = Counter(routine.name for _, routine in found)
    used: set[str] = {MORE}
    result: list[Choice] = []
    for index, (owner, routine) in enumerate(found, 1):
        label = routine.name if names[routine.name] == 1 else f"{routine.name} ({index})"
        while label in used:
            label += f" ({index})"
        used.add(label)
        result.append(Choice(label, owner, routine.instruction[:180]))
    return result


def page(database: sqlite3.Connection, receipt: str, number: int) -> tuple[list[Choice], bool]:
    remaining = choices(database, receipt)[number * 3 :]
    return (remaining[:3], True) if len(remaining) > 4 else (remaining, False)


def parse(question_id: str) -> tuple[str, int] | None:
    parts = question_id.split(":")
    if len(parts) not in {2, 3} or parts[0] != "event-owner":
        return None
    if len(parts) == 3 and not parts[2].isdigit():
        return None
    return parts[1], int(parts[2]) if len(parts) == 3 else 0


def ask(
    database: sqlite3.Connection, task: tasks.Task, receipt: str, number: int, now: float
) -> None:
    selected, more = page(database, receipt, number)
    reason = (
        "More than one of your routines covers this change, and they would handle it "
        "differently, so none of them has run yet. Choose the one that should handle it; it "
        "runs with its own permissions only. "
        + " ".join(f"{choice.label}: {choice.instruction}" for choice in selected)
    )
    options = [choice.label for choice in selected] + ([MORE] if more else [])
    database.execute(
        "INSERT INTO task_steps VALUES(?,?,?,?,'completed',?)",
        (
            task.id,
            f"event-owner:{receipt}:{number}",
            ASK_USER_QUESTION,
            json.dumps({"questions": [{"question": reason, "options": options}]}),
            json.dumps({"message": reason}),
        ),
    )
    tasks.finish(database, task, "waiting", now=now, wait_reason="answer", result=reason)


def record_answer(
    database: sqlite3.Connection, task: tasks.Task, question_id: str, text: str, now: float
) -> None:
    question = database.execute(
        "SELECT arguments FROM task_steps WHERE task_id=? AND call_id=?", (task.id, question_id)
    ).fetchone()
    database.execute(
        "INSERT OR IGNORE INTO execution_answers VALUES(?,?,?,?,?)",
        (task.id, question_id, json.dumps(json.loads(question[0])["questions"]), text, now),
    )
