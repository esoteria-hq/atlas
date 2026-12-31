"""Retrying `video_answers.asked` preserves the existing question, answer, and ordering."""

from contextlib import closing

from atlas.store import tasks, video_answers
from atlas.store.db import connect, transaction
from atlas.store.sessions import Message, add_message, create_session
from atlas.store.video_answers import Answer


def test_asked_retry_preserves_existing_answer_and_asked_at_order() -> None:
    with closing(connect()) as database:
        create_session(database, "s-vid", source="chat", model="gpt-6-luna", now=1.0)
        msg1 = add_message(database, "s-vid", Message(role="user", content="first"), now=1.0)
        msg2 = add_message(database, "s-vid", Message(role="user", content="second"), now=2.0)
        task1 = tasks.begin(
            database,
            session_id="s-vid",
            message_id=msg1,
            instruction="first",
            trigger="chat",
            toolset="chat",
            owner="w1",
            now=100.0,
        )
        task2 = tasks.begin(
            database,
            session_id="s-vid",
            message_id=msg2,
            instruction="second",
            trigger="chat",
            toolset="chat",
            owner="w1",
            now=150.0,
        )
        with transaction(database):
            database.execute(
                "INSERT INTO message_files(id, session_id, message_id, name, media_type, size,"
                " received, created_at) VALUES('file-1', 's-vid', ?, 'demo.mp4', 'video/mp4',"
                " 1024, 1, 1.0)",
                (msg1,),
            )
            video_answers.asked(database, task1.id, "file-1", "First question", now=100.0)
            video_answers.answered(database, task1.id, "First answer")
            video_answers.asked(database, task2.id, "file-1", "Second question", now=150.0)
            video_answers.answered(database, task2.id, "Second answer")

        with transaction(database):
            video_answers.asked(database, task1.id, "file-1", "Retried question", now=200.0)

        assert video_answers.of_file(database, "file-1") == [
            Answer("First question", "First answer"),
            Answer("Second question", "Second answer"),
        ]
