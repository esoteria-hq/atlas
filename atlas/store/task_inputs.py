"""File input ownership and pending question fences for chat and durable card communication."""

import sqlite3
from dataclasses import dataclass

from atlas.store import execution_cards, message_files, question_steps, sessions, tasks


@dataclass(frozen=True)
class PendingQuestion:
    task_id: str
    session_id: str
    question_id: str


def pending(database: sqlite3.Connection, task_id: str, question_id: str | None) -> PendingQuestion:
    task = tasks.find(database, task_id)
    if task is None or task.status != "waiting" or task.wait_reason != "answer":
        raise message_files.Refused("This task is no longer waiting for that input.")
    if execution_cards.owning_card(database, task.id) is None:
        raise message_files.Refused("This upload needs its owning communication card.")
    row = question_steps.newest(database, task_id)
    if row is None or not question_id or row[0] != question_id:
        raise message_files.Refused("The question changed. Refresh before uploading.")
    return PendingQuestion(task_id, task.session_id, question_id)


def bind(database: sqlite3.Connection, file_id: str, question: PendingQuestion) -> None:
    database.execute(
        "INSERT INTO execution_input_files VALUES(?,?,?)",
        (file_id, question.task_id, question.question_id),
    )


def unbind(database: sqlite3.Connection, task_id: str, question_id: str, file_id: str) -> bool:
    """The file no longer goes with the waiting question's answer; False when it wasn't bound
    there unanswered. Refused once that question is no longer the one waiting."""
    pending(database, task_id, question_id)
    removed = database.execute(
        "DELETE FROM execution_input_files WHERE file_id=? AND task_id=? AND question_id=? "
        "AND file_id IN (SELECT id FROM message_files WHERE message_id IS NULL)",
        (file_id, task_id, question_id),
    ).rowcount
    return removed > 0


def check_file(database: sqlite3.Connection, file_id: str) -> None:
    row = database.execute(
        "SELECT task_id,question_id FROM execution_input_files WHERE file_id=?", (file_id,)
    ).fetchone()
    if row:
        pending(database, row[0], row[1])


def for_answer(
    database: sqlite3.Connection, task: tasks.Task, version: str | None, ids: list[str]
) -> list[message_files.MessageFile]:
    if not ids:
        return []
    session = sessions.find_session(database, task.session_id)
    if (
        task.parent_id is None
        and task.trigger == "chat"
        and session is not None
        and session.source == "chat"
        and version
        and execution_cards.owning_card(database, task.id) is None
    ):
        for file_id in ids:
            if database.execute(
                "SELECT 1 FROM execution_input_files WHERE file_id=?", (file_id,)
            ).fetchone():
                raise message_files.Refused("This file belongs to another task or question.")
        return message_files.for_message(database, task.session_id, ids)
    pending(database, task.id, version)
    for file_id in ids:
        row = database.execute(
            "SELECT task_id,question_id FROM execution_input_files WHERE file_id=?", (file_id,)
        ).fetchone()
        if row is None or row[0] != task.id or row[1] != version:
            raise message_files.Refused("This file belongs to another task or question.")
    return message_files.for_message(database, task.session_id, ids)


def retained(
    database: sqlite3.Connection, task_id: str, question_id: str
) -> list[message_files.MessageFile]:
    ids = [
        row[0]
        for row in database.execute(
            "SELECT f.file_id FROM execution_input_files f JOIN message_files m ON m.id=f.file_id "
            "WHERE f.task_id=? AND f.question_id=? AND m.message_id IS NOT NULL "
            "AND m.digest IS NOT NULL ORDER BY m.created_at,f.file_id",
            (task_id, question_id),
        )
    ]
    task = tasks.find(database, task_id)
    return message_files.for_message(database, task.session_id, ids) if task else []


def finished_pending(
    database: sqlite3.Connection, task_id: str, question_id: str
) -> list[message_files.MessageFile]:
    question = pending(database, task_id, question_id)
    ids = [
        row[0]
        for row in database.execute(
            "SELECT f.file_id FROM execution_input_files f JOIN message_files m ON m.id=f.file_id "
            "WHERE f.task_id=? AND f.question_id=? AND m.message_id IS NULL "
            "AND m.digest IS NOT NULL ORDER BY m.created_at,f.file_id LIMIT 10",
            (task_id, question_id),
        )
    ]
    return message_files.for_message(database, question.session_id, ids)


def readable_for_task(
    database: sqlite3.Connection, task: tasks.Task, file_id: str
) -> message_files.MessageFile | None:
    """For a Subagent, a file its chat reads itself: one uploaded in the chat it works for and
    wholly arrived (`message_files.in_session`, as the chat's own reads take it), such as the
    template deck a deck's builder starts from; never another chat's. Else retained input, which
    may be read only by its owning card's task family or discussion."""
    if task.parent_id:
        sent = message_files.in_session(database, tasks.root(database, task).session_id, file_id)
        if sent is not None:
            return sent
    row = database.execute(
        "SELECT task_id FROM execution_input_files WHERE file_id=?", (file_id,)
    ).fetchone()
    owner = tasks.find(database, row[0]) if row else None
    if owner is None:
        return None
    destination = execution_cards.owning_card(database, task.id)
    original = execution_cards.owning_card(database, owner.id)
    if destination is None or destination != original:
        return None
    file = message_files.in_session(database, owner.session_id, file_id)
    return file if file and file.message_id is not None else None
