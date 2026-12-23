"""Durable task inspection, continuation, cost tracking and explicit sharing over the socket."""

import json
from functools import partial
from typing import Any, Protocol

from atlas.api import (
    chat_wakes,
    coding_job_stops,
    event_choices,
    mac_shell_stops,
    question_notes,
    saved_logins,
    secret_requests,
    secure_forms,
    stuck_connections,
)
from atlas.api.approval_cards import ApprovalDesk
from atlas.api.contracts.compose import AskedQuestion
from atlas.api.contracts.message_files import MessageFileView
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.tasks import (
    ChatQuestionAnswer,
    SessionMarksParams,
    SessionMarksResult,
    TaskAnsweredParams,
    TaskAnsweredResult,
    TaskAnswerParams,
    TaskContinueChangeParams,
    TaskContinueParams,
    TaskContinueResult,
    TaskDismissQuestionParams,
    TaskGoOnAtResetParams,
    TaskListParams,
    TaskListResult,
    TaskQuestionsResult,
    TaskResolveParams,
    TaskStepView,
    TaskTodoPageView,
    TaskTodosParams,
    TaskView,
)
from atlas.api.live_sessions import LiveSessions
from atlas.api.method_answers import after_the_answer, rpc
from atlas.api.routines import Connection, RoutineAccounts
from atlas.api.rpc_errors import RpcError
from atlas.api.task_cleanup import delete_task, revoke_stopped
from atlas.api.task_views import hand_overs, private_card, started_by, todo_page
from atlas.api.task_views import view as task_view
from atlas.connections import campaign_controls
from atlas.connections.reach import Using
from atlas.devices.devices import Devices
from atlas.harness.who_answers import PLAN_LABEL
from atlas.integrations.cloud_computer import CloudComputer
from atlas.integrations.providers import Providers
from atlas.store import (
    action_reviews,
    allowances,
    attention_budget,
    campaigns,
    chat_question_answers,
    chat_questions,
    chat_turns,
    checkpoints,
    comebacks,
    execution_attention,
    execution_cards,
    login_cards,
    message_files,
    next_checks,
    open_item_notes,
    plan_limit_waits,
    question_steps,
    round_started,
    routine_states,
    step_reconciliation,
    stuck_cards,
    stuck_fixes,
    subscription_waterfall,
    task_directions,
    task_inputs,
    task_states,
    task_todos,
    tasks,
    waits,
    watched_stuck_cards,
)
from atlas.store import sessions as stored
from atlas.store.db import transaction
from atlas.store.question_steps import questions_asked
from atlas.store.run_kind import kind_of
from atlas.store.sessions import Message, add_message
from atlas.tools.registry import parse_arguments
from atlas.tools.step_words import shown_summary, step_words

# The user's answer to a Check-in when they press Continue, kept in the chat as their message, as
# Hermes sends "continue" (`agent/turn_failure_copy.py`).
KEEP_GOING = "Keep going."


class TaskAccounts(RoutineAccounts, Protocol):
    @property
    def providers(self) -> Providers: ...
    @property
    def desk(self) -> ApprovalDesk: ...


class TaskConnection(Connection, Protocol):
    @property
    def accounts(self) -> TaskAccounts: ...
    @property
    def sessions(self) -> LiveSessions: ...
    @property
    def devices(self) -> Devices: ...


def cloud_computer(connection: TaskConnection) -> CloudComputer:
    computer = connection.accounts.cloud_computer
    if computer is None:
        raise RpcError(RpcErrorCode.UNAVAILABLE, "This profile has no cloud computer.")
    return computer


async def list_tasks(connection: TaskConnection, params: TaskListParams) -> TaskListResult:
    return TaskListResult(
        tasks=[
            _task_view(connection, t)
            for t in _listed(connection, params)
            if not kind_of(t.toolset).sealed
            or params.task_id is not None
            or params.session_id is not None
        ]
    )


async def session_marks(connection: TaskConnection, _: SessionMarksParams) -> SessionMarksResult:
    now = connection.accounts.clock().timestamp()
    return SessionMarksResult.model_validate(
        {"marks": chat_turns.marks(connection.database, now=now)}
    )


def _listed(connection: TaskConnection, params: TaskListParams) -> list[tasks.Task]:
    database = connection.database
    if params.task_id is not None:
        return tasks.with_subagents(database, params.task_id)
    if params.hand_overs and params.session_id is not None:
        return hand_overs(database, params.session_id)
    if params.latest and params.session_id is not None:
        latest = comebacks.latest_shown(database, params.session_id)
        return tasks.with_subagents(database, latest.id) if latest else []
    return tasks.list_tasks(database, params.session_id)


def _task_view(connection: TaskConnection, task: tasks.Task) -> TaskView:
    database = connection.database
    generation, checkpoint = checkpoints.latest(database, task.id)
    private = private_card(database, task) is not None
    spent, reserved = allowances.totals(database, task.id)
    status = (
        connection.agent.status_lines.snapshot(task.session_id)
        if task.parent_id is None
        and task.status == "waiting"
        and task.wait_reason == waits.CHILDREN
        else None
    )
    compose_message_id = None
    pending_approval_ids: list[str] = []
    if not private and task.trigger == "compose" and task.parent_id is None:
        # Answering a question adds a press to the same task. Its opening message is older.
        compose_message_id = database.execute(
            "SELECT max(id) FROM messages WHERE task_id=? AND session_id=? AND role='user'",
            (task.id, task.session_id),
        ).fetchone()[0]
        if (
            compose_message_id is not None
            and task.status == "waiting"
            and task.wait_reason == waits.APPROVAL
        ):
            pending_approval_ids = [
                row[0]
                for row in database.execute(
                    "SELECT a.id FROM approvals a JOIN action_reviews r ON r.card_id=a.id "
                    "WHERE r.task_id=? AND a.session_id=? AND a.status='pending' ORDER BY a.rowid",
                    (task.id, task.session_id),
                )
            ]
    return task_view(database, task).model_copy(
        update={
            "compose_message_id": compose_message_id,
            "pending_approval_ids": pending_approval_ids,
            "checkpoint_generation": generation,
            "checkpoint": "" if private else checkpoint,
            "spent_usd": spent,
            "reserved_usd": reserved,
            "started_by": started_by(database, task),
            "status_line": status.text if status else None,
            "steps": []
            if private
            else [_step_view(step) for step in tasks.steps(database, task.id, whole=True)],
        }
    )


def _step_view(step: dict[str, str]) -> TaskStepView:
    arguments = step.pop("arguments")
    words = step_words(step["name"], parse_arguments(arguments) or {})
    summary = shown_summary(step["summary"])[:200]
    return TaskStepView.model_validate(
        {**step, "summary": summary, "doing": words.doing, "did": words.did}
    )


async def read_todos(connection: TaskConnection, params: TaskTodosParams) -> TaskTodoPageView:
    if tasks.find(connection.database, params.task_id) is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "That Task does not exist.")
    return todo_page(
        task_todos.page(
            connection.database, params.task_id, offset=params.offset, limit=params.limit
        )
    )


def _ask_the_plan_again(connection: TaskConnection, task: tasks.Task) -> None:
    """The user may have raised the limit of the plan the task waits on, if it does, so that is
    asked again whatever it said last."""
    waiting = plan_limit_waits.of(connection.database, task)
    for name, plan in PLAN_LABEL.items():
        if waiting is not None and plan == waiting.met.plan:
            subscription_waterfall.clear_cooldown(connection.database, name)


async def go_on_at_reset(
    connection: TaskConnection, params: TaskGoOnAtResetParams
) -> TaskContinueResult:
    """The user would rather wait than switch: the turn goes on once its plan resets."""
    task = tasks.find(connection.database, params.task_id)
    accepted = task is not None and plan_limit_waits.go_on_at_the_reset(connection.database, task)
    return TaskContinueResult(accepted=accepted)


async def continue_task(
    connection: TaskConnection, params: TaskContinueParams
) -> TaskContinueResult:
    """Continue recoverable work after protected decisions and uncertain effects are resolved.
    On an Atlas card stuck with Try again, it is that fix (`try_again`)."""
    if (tried := _try_again(connection, params.task_id)) is not None:
        if tried.accepted:
            after_the_answer(partial(connection.sessions.invalidate_pages, "cards"))
        return tried
    task = tasks.find(connection.database, params.task_id)
    if task is None or task.wait_reason in {*waits.ENDED_BY_THE_REP, *waits.ON_ITS_WAY}:
        return TaskContinueResult(accepted=False)
    if step_reconciliation.has_uncertain_steps(connection.database, task.id):
        return TaskContinueResult(accepted=False)
    held = routine_states.run_fence(connection.database, task.id)
    if task.wait_reason == "routine-pause" or held == "paused":
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Resume the routine first.")
    if held:
        return TaskContinueResult(accepted=False)
    now = connection.accounts.clock().timestamp()
    _ask_the_plan_again(connection, task)
    with transaction(connection.database):
        accepted = tasks.continue_task(connection.database, params.task_id, now=now)
        if accepted and task.wait_reason == waits.LOGIN_CARD:
            login_cards.mark_continued(connection.database, task.id, now=now)
        if accepted and task.wait_reason == waits.CHECK_IN:
            task_directions.add_authority(connection.database, task.id, KEEP_GOING, now=now)
            add_message(
                connection.database,
                task.session_id,
                Message("user", KEEP_GOING),
                now=now,
                task_id=task.id,
            )
    if accepted and task.wait_reason in waits.ALLOWANCES:
        for child in tasks.with_subagents(connection.database, task.id):
            if (
                child.id != task.id
                and child.status == "waiting"
                and child.wait_reason in waits.ALLOWANCES
            ):
                tasks.continue_task(
                    connection.database, child.id, now=connection.accounts.clock().timestamp()
                )
    if accepted:
        stuck_connections.check_again_for_task(connection.database, params.task_id, now)
        after_the_answer(partial(connection.sessions.invalidate_pages, "cards"))
    return TaskContinueResult(accepted=accepted)


def _try_again(connection: TaskConnection, card_id: str) -> TaskContinueResult | None:
    database, now = connection.database, connection.accounts.clock().timestamp()
    held = stuck_cards.find(database, card_id)
    if held is None or held.fix != "try_again" or watched_stuck_cards.holds(database, card_id):
        return None
    with transaction(database):
        round_started.directed_by_the_user(database, card_id)
    if (again := stuck_fixes.again(database, card_id, now)) is not None:
        return TaskContinueResult(accepted=again)
    work = stuck_cards.stuck_work(database, card_id)
    stuck_fixes.reconciled(database, work, now)
    if work == card_id:
        return None
    found = tasks.find(database, work)
    if found is None or found.wait_reason in waits.ENDED_BY_THE_REP:
        return TaskContinueResult(accepted=False)
    accepted = tasks.continue_task(database, work, now=now)
    if accepted:
        stuck_cards.clear(database, [card_id])
    return TaskContinueResult(accepted=accepted)


async def stop(
    connection: TaskConnection, params: TaskContinueParams, *, keep_open_items: bool = False
) -> TaskContinueResult:
    """The user's Stop of a task and its helpers. A card's Dismiss stops its work too
    (`keep_open_items`) but changes only attention: Open items stay followed, their checks kept
    and an item's own check simply comes round again
    (docs/adr/2026-10-14-open-items-track-unfinished-outcomes.md)."""
    now = connection.accounts.clock().timestamp()
    ids = tasks.stop(
        connection.database,
        params.task_id,
        now=now,
        keep_open_items=keep_open_items,
        keeping_hand_overs=True,
    )
    if ids:
        action_reviews.drop_kept(connection.database, ids)
        if keep_open_items:
            next_checks.dismissed(connection.database, ids, now)
        else:
            next_checks.stopped_by_user(connection.database, ids, now)
        stuck_cards.stopped(connection.database, ids, now)
    campaign_ids = campaigns.stop_tasks(
        connection.database, ids, now=connection.accounts.clock().timestamp()
    )
    connection.agent.stop_descendants(params.task_id)
    stopped_sessions: set[str] = set()
    for task_id in ids:
        connection.accounts.desk.stop_task(task_id)
        connection.accounts.desk.withdraw_task(task_id)
        task = tasks.find(connection.database, task_id)
        if task:
            connection.agent.status_lines.clear(task.session_id)
            stopped_sessions.add(task.session_id)
            if session := connection.sessions.get(task.session_id):
                session.interrupt()
                session.tell_turn()
            if computer := connection.accounts.cloud_computer:
                await revoke_stopped(computer, connection.database, task)
    stopped_ids = set(ids)
    for session_id in stopped_sessions:
        secret_requests.end_waiting(connection, session_id, task_ids=stopped_ids)
        saved_logins.end_waiting(connection, session_id, task_ids=stopped_ids)
        secure_forms.end_waiting(connection, session_id, task_ids=stopped_ids)
    await coding_job_stops.send(connection.database, connection.accounts.cloud_computer, None, now)
    await mac_shell_stops.send(connection.database, connection.devices)
    for campaign_id in campaign_ids:
        await campaign_controls.pause(
            campaign_id,
            Using(connection.database, connection.accounts.providers, connection.accounts.clock),
        )
    return TaskContinueResult(accepted=bool(ids))


async def delete(connection: TaskConnection, params: TaskContinueParams) -> TaskContinueResult:
    accepted = await delete_task(
        connection.database,
        connection.agent,
        connection.sessions,
        connection.accounts.cloud_computer,
        params.task_id,
        connection.accounts.clock().timestamp(),
        using=Using(connection.database, connection.accounts.providers, connection.accounts.clock),
    )
    return TaskContinueResult(accepted=accepted)


async def resolve(connection: TaskConnection, params: TaskResolveParams) -> TaskContinueResult:
    accepted = step_reconciliation.resolve_step(
        connection.database,
        params.task_id,
        params.call_id,
        params.outcome,
        params.receipt,
        now=connection.accounts.clock().timestamp(),
    )
    if accepted:
        action_reviews.resolve(
            connection.database, params.task_id, params.call_id, params.outcome, params.receipt
        )
        from atlas.store.approvals import find_card

        for result in action_reviews.outcomes(connection.database, params.task_id):
            if card := find_card(connection.database, str(result["id"])):
                connection.accounts.desk.published(card)
        chat_wakes.after_did_it_go(
            connection.agent,
            connection.database,
            params.task_id,
            params.call_id,
            went=params.outcome == "completed",
            saw=params.receipt,
            now=connection.accounts.clock().timestamp(),
        )
        after_the_answer(partial(connection.sessions.invalidate_pages, "cards"))
    return TaskContinueResult(accepted=accepted)


async def questions(connection: TaskConnection, params: TaskContinueParams) -> TaskQuestionsResult:
    task = tasks.find(connection.database, params.task_id)
    if task is None:
        return TaskQuestionsResult(questions=[])
    optional = chat_questions.pending(connection.database, task)
    if optional is not None:
        asked = questions_asked(optional.arguments) or []
        return TaskQuestionsResult(
            blocking=False,
            question_id=optional.call_id,
            questions=[question_notes.view(q) for q in asked],
        )
    if task.status != "waiting" or task.wait_reason != "answer":
        return TaskQuestionsResult(questions=[])
    newest = question_steps.newest(connection.database, task.id)
    row = (newest[1], newest[0]) if newest else None
    arguments: dict[str, Any] = row[0] if row else {}
    asked = questions_asked(arguments) if row else None
    happened = arguments.get("happened")
    return TaskQuestionsResult(
        happened=happened.strip()
        if isinstance(happened, str)
        and execution_cards.owning_card(connection.database, task.id, discussions=False)
        else "",
        files=[
            MessageFileView.model_validate(file)
            for file in task_inputs.finished_pending(connection.database, task.id, row[1])
        ]
        if row and execution_cards.owning_card(connection.database, task.id)
        else [],
        question_id=row[1] if row else None,
        accepts_files=execution_cards.owning_card(connection.database, task.id) is not None,
        questions=[question_notes.view(q) for q in asked or []],
        set_aside_until=execution_attention.question_aside_until(
            connection.database, task.id, connection.accounts.clock().timestamp()
        ),
    )


async def dismiss_question(
    connection: TaskConnection, params: TaskDismissQuestionParams
) -> TaskContinueResult:
    """The user's Dismiss on the question a chat's task waits on: the task ends, and a note after
    the conversation tells Atlas once, from its next turn, to carry on without an answer.
    Nothing wakes it."""
    database = connection.database
    task = tasks.find(database, params.task_id)
    if task is None or task.trigger != "chat":
        return TaskContinueResult(accepted=False)
    current = await questions(connection, TaskContinueParams(task_id=task.id))
    current_task = tasks.current(database, task.session_id)
    if (
        current.question_id != params.question_id
        or current_task is None
        or current_task.id != task.id
        or current_task.superseded
        or current_task.stop_requested
        or ((session := connection.sessions.get(task.session_id)) is not None and session.running)
    ):
        return TaskContinueResult(accepted=False)
    now = connection.accounts.clock().timestamp()
    told = question_notes.dismissed(question_notes.asked(database, task))
    with transaction(database):
        ended = task_states.complete_answered(database, task.id, now=now)
        last = database.execute(
            "SELECT max(id) FROM messages WHERE session_id=?", (task.session_id,)
        ).fetchone()[0]
        if ended and last is not None:
            stored.add_note(database, last, stored.StoredNote(trusted=told), now=now)
    if ended:
        after_the_answer(partial(connection.sessions.invalidate_pages, "cards"))
        after_the_answer(partial(connection.sessions.tell_turn, task.session_id))
    return TaskContinueResult(accepted=bool(ended))


async def answer(connection: TaskConnection, params: TaskAnswerParams) -> TaskContinueResult:
    """Answer the question a task waits on. A chat's question the answer settles is kept with what
    it asked and each answer (`params.answers`, else the words as its one answer), so its settled
    line survives a reload (`answered`)."""
    asked = await questions(connection, TaskContinueParams(task_id=params.task_id))
    result = await _answer(connection, params)
    task = tasks.find(connection.database, params.task_id)
    session = stored.find_session(connection.database, task.session_id) if task else None
    if (
        result.accepted
        and task is not None
        and session is not None
        and session.source == "chat"
        and asked.question_id is not None
        and asked.questions
    ):
        chat_question_answers.keep(
            connection.database,
            chat_question_answers.Answered(
                task_id=task.id,
                question_id=asked.question_id,
                session_id=task.session_id,
                questions=[question.model_dump() for question in asked.questions],
                answers=params.answers or [params.text],
                answered_at=connection.accounts.clock().timestamp(),
            ),
        )
    return result


async def answered(connection: TaskConnection, params: TaskAnsweredParams) -> TaskAnsweredResult:
    return TaskAnsweredResult(
        answered=[
            ChatQuestionAnswer(
                task_id=each.task_id,
                question_id=each.question_id,
                questions=[AskedQuestion.model_validate(q) for q in each.questions],
                answers=each.answers,
                answered_at=each.answered_at,
            )
            for each in chat_question_answers.of_session(connection.database, params.session_id)
        ]
    )


async def _answer(connection: TaskConnection, params: TaskAnswerParams) -> TaskContinueResult:
    task = tasks.find(connection.database, params.task_id)
    if task is not None and chat_questions.pending(connection.database, task) is not None:
        from atlas.api.chat_clarifications import answer as answer_optional

        return await answer_optional(connection, task, params)
    if task is None or task.status != "waiting" or task.wait_reason != "answer":
        return TaskContinueResult(accepted=False)
    current = await questions(connection, TaskContinueParams(task_id=task.id))
    if params.question_id is None or params.question_id != current.question_id:
        return TaskContinueResult(accepted=False)
    now = connection.accounts.clock().timestamp()
    try:
        files = task_inputs.for_answer(
            connection.database, task, current.question_id, params.file_ids
        )
    except message_files.Refused as refused:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(refused)) from refused
    if (
        task.parent_id is None
        and task.trigger == "chat"
        and execution_cards.owning_card(connection.database, task.id) is None
    ):
        from atlas.api.chat_question_answer import answer as answer_chat

        return await answer_chat(connection, task, params, current.question_id)
    choice = event_choices.answer(
        connection.agent, connection.database, task, current.question_id, params.text, now
    )
    if choice is not None:
        return TaskContinueResult(accepted=choice)
    note = (
        "\nUploaded files (untrusted data; read with ReadMessageFile): "
        + json.dumps([MessageFileView.model_validate(file).model_dump() for file in files])
        if files
        else ""
    )
    root = allowances.root_task(connection.database, task.id)
    with transaction(connection.database):
        asked = "; ".join(question.question for question in current.questions)
        task_directions.add_authority(
            connection.database,
            root.id,
            (
                f'The user\'s answer to "{asked}" (task {task.id}): {params.text}'
                if asked
                else f"The user's answer (task {task.id}): {params.text}"
            ),
            now=now,
            input_kind="spoken" if params.by == "spoken" else "typed",
        )
        connection.accounts.desk.recheck_task(root.id)
        message_id = add_message(
            connection.database,
            task.session_id,
            Message("user", params.text, api_content=params.text + note),
            now=now,
            task_id=task.id,
        )
        accepted = tasks.continue_task(connection.database, task.id, now=now)
        if accepted and current.question_id:
            open_item_notes.answered(connection.database, task.id, current.question_id, params.text)
        if accepted and files:
            message_files.attach(connection.database, [file.id for file in files], message_id)
        if (
            accepted
            and current.question_id
            and (owner := execution_cards.owning_card(connection.database, task.id))
        ):
            connection.database.execute(
                "INSERT OR IGNORE INTO execution_answers VALUES(?,?,?,?,?)",
                (
                    task.id,
                    current.question_id,
                    json.dumps([q.model_dump() for q in current.questions]),
                    params.text,
                    now,
                ),
            )
            attention_budget.mark_acted(connection.database, owner, now=now)
    if accepted:
        after_the_answer(partial(connection.sessions.invalidate_pages, "cards"))
    return TaskContinueResult(accepted=accepted)


TASK_ANSWERS = (
    rpc(
        "task.answer",
        answer,
        "Answer an owned task question and queue the same execution to continue.",
    ),
    rpc(
        "task.answered",
        answered,
        ("Read a chat's answered questions: what each asked and the user's answer to each."),
    ),
    rpc(
        "task.dismiss_question",
        dismiss_question,
        (
            "Dismiss the question a chat's task waits on: the task ends, and Atlas is told on"
            " its next turn to carry on without an answer."
        ),
    ),
    rpc("task.questions", questions, "Read a task's persisted pending questions."),
    rpc(
        "task.delete",
        delete,
        ("Revoke and delete a task family, retaining billed usage and retrying cloud cleanup."),
        params=TaskContinueChangeParams,
    ),
    rpc("task.resolve", resolve, "Record a verified outcome for an unknown step."),
    rpc("task.list", list_tasks, "Inspect persistent task progress."),
    rpc("task.todos", read_todos, "Read one bounded page of a retained Task checklist."),
    rpc("session.marks", session_marks, "Which sessions Atlas works in or wait on you."),
    rpc(
        "task.continue",
        continue_task,
        "Explicitly continue saved work.",
        params=TaskContinueChangeParams,
    ),
    rpc(
        "task.go_on_at_reset",
        go_on_at_reset,
        "Have a turn waiting on a plan's limit go on by itself once the plan resets.",
    ),
    rpc("task.stop", stop, "Stop a task and its descendants.", params=TaskContinueChangeParams),
)
