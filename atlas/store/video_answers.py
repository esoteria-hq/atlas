"""What the watchVideo Subagent answered about a video the user sent in chat, kept with the
file."""

import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class Answer:
    question: str
    answer: str


def asked(
    database: sqlite3.Connection, task_id: str, file_id: str, question: str, now: float
) -> None:
    """In the caller's transaction; asking again (its start retried) changes nothing."""
    database.execute(
        "INSERT OR REPLACE INTO video_answers(task_id,file_id,question,answer,asked_at) "
        "VALUES(?,?,?,NULL,?)",
        (task_id, file_id, question, now),
    )


def answered(database: sqlite3.Connection, task_id: str, answer: str) -> None:
    """In the caller's transaction."""
    database.execute(
        "UPDATE video_answers SET answer=? WHERE task_id=? AND answer IS NULL", (answer, task_id)
    )


def of_file(database: sqlite3.Connection, file_id: str) -> list[Answer]:
    """The answers kept about the file, oldest first."""
    return [
        Answer(row[0], row[1])
        for row in database.execute(
            "SELECT question,answer FROM video_answers WHERE file_id=? AND answer IS NOT NULL "
            "ORDER BY asked_at",
            (file_id,),
        )
    ]
