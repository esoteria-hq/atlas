"""A chat's answered questions: what each question asked (its words and options) and the user's
answer to each, kept once per question as the answer is taken, so the settled line under the reply
that asked survives a reload. Running the keep twice keeps the first."""

import json
import sqlite3
from dataclasses import dataclass

from atlas.store.db import transaction


@dataclass(frozen=True)
class Answered:
    task_id: str
    question_id: str
    session_id: str
    # Each question as asked: `AskedQuestion`'s fields.
    questions: list[dict[str, object]]
    # One answer per question, as its settled line says it.
    answers: list[str]
    answered_at: float


def keep(database: sqlite3.Connection, answered: Answered) -> None:
    with transaction(database):
        database.execute(
            "INSERT OR IGNORE INTO chat_question_answers(task_id,question_id,session_id,questions,"
            "answers,answered_at) VALUES(?,?,?,?,?,?)",
            (
                answered.task_id,
                answered.question_id,
                answered.session_id,
                json.dumps(answered.questions),
                json.dumps(answered.answers),
                answered.answered_at,
            ),
        )


def of_session(database: sqlite3.Connection, session_id: str) -> list[Answered]:
    """The session's answered questions, oldest first."""
    return [
        Answered(row[0], row[1], row[2], json.loads(row[3]), json.loads(row[4]), row[5])
        for row in database.execute(
            "SELECT task_id,question_id,session_id,questions,answers,answered_at "
            "FROM chat_question_answers WHERE session_id=? ORDER BY answered_at,rowid",
            (session_id,),
        )
    ]
