"""What follows a run's step, read from the run alone: whether a Subagent's call leaves it waiting
on the user's Hand back, the note that nudges the user's conversation to delegate, and whether a run
ending on words gets the to-do or the undelivered-reply reminder."""

from typing import TYPE_CHECKING

from atlas.harness import undelivered_reply
from atlas.harness.delegating_prompt import DELEGATE_NOW, HANDED_OFF
from atlas.harness.openai_transport import ModelReply
from atlas.store import chat_questions, task_todos, waits
from atlas.store.sessions import ToolCall
from atlas.tool_names import current_name
from atlas.tools.registry import (
    GET_DYNAMIC_TOOLS,
    SUBAGENT_TOOLS,
    concrete_call,
    parse_arguments,
    waits_on,
)

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext

_BOOKKEEPING = SUBAGENT_TOOLS | {
    "TodoWrite",
    "SendToUser",
    "ReactToMessage",
    "Skill",
    "GetWeather",
    GET_DYNAMIC_TOOLS,
}


def hands_over_after(run: "RunContext", reply: ModelReply, call_id: str) -> bool:
    """Whether call `call_id` of `reply`, which ended the run, leaves a Subagent waiting on the
    user's Hand back (its tool's `waits_on`): no word from its parent may carry it on after it,
    as only the user's press ends a hand-over."""
    return any(call.call_id == call_id and hands_over(run, call) for call in reply.tool_calls)


def hands_over(run: "RunContext", call: ToolCall) -> bool:
    """Whether `call`, which ended a Subagent's run, leaves it waiting on the user's Hand back."""
    task = run.tool_context.run_state.task
    if task is None or task.parent_id is None:
        return False
    name, arguments = concrete_call(call.name, call.arguments)
    return waits_on(name, parse_arguments(arguments) or {}) == waits.SIGN_IN


def nudge(run: "RunContext", names: list[str], *, started: bool) -> bool:
    """In the user's own conversation (its kind's, whose prompt tells it to delegate), the note its
    newest tool result gets: once its first Subagent started, `HANDED_OFF`; once its own second
    round passed with none started, `DELEGATE_NOW`. Each is sent once a run. Returns whether this
    call counted as a round or a hand-off."""
    if (
        not run.tool_context.run.kind.own_conversation
        or run.tool_context.run.kind.name == "code"
        or run.handed_off
    ):
        return False
    if started:
        run.handed_off = True
        run.delegate_note = HANDED_OFF
        return True
    if any(current_name(name) not in _BOOKKEEPING for name in names):
        run.own_rounds += 1
        if run.own_rounds == 2:
            run.delegate_note = DELEGATE_NOW
        return True
    return False


def owes_send(run: "RunContext", reply: ModelReply, grace: bool) -> undelivered_reply.Due | None:
    """The reminder the run, ending on `reply`'s words alone, gets once that they reached nobody
    (`undelivered_reply`), or None: never on the quantum's last call or once the user stopped
    it."""
    if (
        not run.speaks
        or reply.tool_calls
        or grace
        or run.control.stop_requested
        or run.control.restart_requested
    ):
        return None
    return undelivered_reply.due(
        run.connection, run.session_id, run.tool_context.run_state.task, run.began_after
    )


def needs_reminder(run: "RunContext", ends_run: bool, reminded: bool, grace: bool) -> bool:
    """Whether the run, ending with its to-do list open and nothing asked, gets one more call
    to settle the list (Hermes's stop gate)."""
    task = run.tool_context.run_state.task
    return bool(
        not ends_run
        and not reminded
        and not grace
        and not run.control.stop_requested
        and not run.control.restart_requested
        and task
        and task_todos.open_items(run.connection, task.id)
        and chat_questions.pending(run.connection, task) is None
    )
