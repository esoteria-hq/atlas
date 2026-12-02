"""An exact chat question answer follows normal chat file/picture admission without a new prompt."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas.api import message_files, question_notes
from atlas.api.contracts.tasks import TaskAnswerParams, TaskContinueParams, TaskContinueResult
from atlas.api.task_admission import resume_answer
from atlas.store import sessions as stored
from atlas.store import tasks
from atlas.store.db import transaction

if TYPE_CHECKING:
    from atlas.api.task_methods import TaskConnection


async def answer(
    connection: TaskConnection, task: tasks.Task, params: TaskAnswerParams, question_id: str | None
) -> TaskContinueResult:
    """Prepare attachments before any admission, then recheck the exact question without yielding
    before claim/message persistence. The engine's ordinary resume keeps pictures and authority."""
    from atlas.api.task_methods import questions

    stored_session = stored.find_session(connection.database, task.session_id)
    if stored_session is None or stored_session.source != "chat" or not question_id:
        return TaskContinueResult(accepted=False)
    files = await message_files.carried(connection, task.session_id, params.file_ids)
    asked = await questions(connection, TaskContinueParams(task_id=task.id))
    # Read after the last await, so a stop or a new wait during it is seen.
    current = tasks.current(connection.database, task.session_id)
    session = connection.sessions.open(task.session_id)
    if (
        current is None
        or current.id != task.id
        or current.status != "waiting"
        or current.wait_reason != "answer"
        or current.stop_requested
        or current.superseded
        or asked.question_id != question_id
        or session.running
    ):
        return TaskContinueResult(accepted=False)
    with transaction(connection.database):
        claimed = resume_answer(connection, task.session_id)
        if claimed is None:
            return TaskContinueResult(accepted=False)
        # Grok Bot's answer note: the model reads which question this answer settles.
        note = question_notes.answering(
            question_id, question_notes.asked(connection.database, task)
        )
        # A widget's pick reads as its option's value; the chat shows the label the user tapped.
        picked = question_notes.picked(connection.database, task, params.text)
        run = connection.agent.run(
            task.session_id,
            params.text,
            trigger="chat",
            toolset=task.toolset,
            resume_task=claimed,
            answer_text=params.text,
            model_text=f"{note}\n{files.model_text(None, picked) or picked}",
            pictures=files.pictures,
            input_kind="spoken" if params.by == "spoken" else "typed",
        )
        message_files.attach(connection, files, run.message_id)
    connection.accounts.desk.recheck_task(task.id)
    session.start_run(params.text, run)
    return TaskContinueResult(accepted=True)
