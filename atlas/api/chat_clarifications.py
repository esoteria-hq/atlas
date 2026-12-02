"""Answer an exact optional chat question without restarting its independent work."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas.api import message_files
from atlas.api.contracts.tasks import TaskAnswerParams, TaskContinueResult
from atlas.api.task_admission import resume_answer
from atlas.harness.control import CorrectionRefused
from atlas.store import chat_questions, task_directions, tasks
from atlas.store.db import transaction
from atlas.store.question_steps import questions_asked

if TYPE_CHECKING:
    from atlas.api.task_methods import TaskConnection


def _take(connection: TaskConnection, task: tasks.Task, params: TaskAnswerParams) -> str:
    """Claim the exact question, and return the answer as the model and the task's direction read
    it: tied to the question it settles, as the blocking path records it, since mid-run it can
    land many steps after the question. The work's cards stay: a refinement isn't a new direction
    and independent work, a card waiting for a yes among it, carries on."""
    claimed = (
        chat_questions.consume(connection.database, task, params.question_id)
        if params.question_id
        else None
    )
    if claimed is None:
        raise CorrectionRefused("That question changed before the answer was taken.")
    asked = "; ".join(q.question for q in questions_asked(claimed.arguments) or [])
    return f'The user\'s answer to "{asked}": {params.text}' if asked else params.text


async def answer(
    connection: TaskConnection, task: tasks.Task, params: TaskAnswerParams
) -> TaskContinueResult:
    """Admit files first, then fence question and direction at persistence, including mid-run."""
    files = await message_files.carried(connection, task.session_id, params.file_ids)
    session = connection.sessions.open(task.session_id)
    try:
        if session.running:

            def prepare() -> str | None:
                settled = _take(connection, task, params)
                task_directions.add_authority(
                    connection.database,
                    task.id,
                    settled,
                    now=connection.accounts.clock().timestamp(),
                    input_kind="spoken" if params.by == "spoken" else "typed",
                )
                connection.accounts.desk.recheck_task(task.id)
                return files.model_text(settled, params.text)

            correction = session.correct(
                params.text,
                None,
                prepare=prepare,
                pictures=files.pictures,
                on_recorded=lambda message: message_files.attach(connection, files, message),
            )
            await correction.taken
        else:
            with transaction(connection.database):
                settled = _take(connection, task, params)
                chat_questions.reopen_completed(
                    connection.database, task.id, now=connection.accounts.clock().timestamp()
                )
                claimed = resume_answer(connection, task.session_id, keep_cards=True)
                if claimed is None:
                    claimed = tasks.claim(
                        connection.database,
                        task.id,
                        connection.agent.owner,
                        now=connection.accounts.clock().timestamp(),
                    )
                if claimed is None:
                    raise CorrectionRefused("This task cannot take that answer now.")
                run = connection.agent.run(
                    task.session_id,
                    params.text,
                    trigger="chat",
                    toolset="chat",
                    resume_task=claimed,
                    answer_text=params.text,
                    answer_authority=settled,
                    model_text=files.model_text(settled, params.text),
                    pictures=files.pictures,
                    input_kind="spoken" if params.by == "spoken" else "typed",
                )
                message_files.attach(connection, files, run.message_id)
            connection.accounts.desk.recheck_task(task.id)
            session.start_run(params.text, run)
    except CorrectionRefused:
        return TaskContinueResult(accepted=False)
    return TaskContinueResult(accepted=True)
