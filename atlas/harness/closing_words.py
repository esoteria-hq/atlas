"""The words a chat run ended on that were sent for it (`speaking`), stored as sent."""

from typing import TYPE_CHECKING

from atlas.store import closing_word_jobs, tasks
from atlas.store.db import transaction
from atlas.store.display_metadata import DisplayMetadata, mark_sent
from atlas.store.sessions import Message, add_message
from atlas.tools.registry import SentMessage

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext


def keep(run: "RunContext", sent: SentMessage) -> None:
    """Store the words the run ended on, sent for it, as sent: its last reply when they are that
    reply's words, else (the answer a to-do reminder held, a stall notice) a private message of
    their own, with the coding jobs whose cards they show, so a reopened chat shows what the user
    saw."""
    task = run.tool_context.run_state.task
    text = sent.content
    with transaction(run.connection):
        if task and not tasks.same_execution(run.connection, task):
            return
        message_id = run.last_reply_id
        row = (
            None
            if message_id is None
            else run.connection.execute(
                "SELECT content FROM messages WHERE id = ?", (message_id,)
            ).fetchone()
        )
        if message_id is not None and row is not None and row[0].strip() == text:
            mark_sent(run.connection, message_id)
        else:
            message_id = add_message(
                run.connection,
                run.session_id,
                Message(
                    "assistant", text, display_metadata=DisplayMetadata(private=True, sent=True)
                ),
                now=run.now(),
                task_id=task.id if task else None,
            )
        closing_word_jobs.keep(run.connection, message_id, sent.coding_jobs)
