"""What a stop, a correction or a restart leaves of a run: the part of the model call it cut short,
kept as the run's reply, and a result for each call it kept from running."""

from collections.abc import Sequence
from dataclasses import replace
from typing import TYPE_CHECKING

from atlas.harness.call_so_far import SoFar
from atlas.harness.events import MessageComplete, RunEvent, ToolComplete
from atlas.harness.tool_call import tool_start
from atlas.harness.tool_results import save_result
from atlas.store import tasks
from atlas.store.db import transaction
from atlas.store.sessions import Message, ToolCall, add_message
from atlas.store.usage import Usage
from atlas.tools.registry import ToolOutcome, concrete_call

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext

# The results for calls a stop kept from running, after Hermes's (`agent/tool_executor.py`, a hard
# stop's `interrupt_skip_wording`), saying what comes next: "did not run" when the stop came before
# the calls' round began, "was not started" after some of them ran. They stay in the history, so
# a later request may run the step again.
_AFTER_A_STOP = (
    "Run nothing else from before the stop unless the user asks again; when you next reply, say "
    "in one line what was done and what was not."
)
CANCELLED = "[Stopped by the user: {name} did not run. " + _AFTER_A_STOP + "]"
SKIPPED = "[Stopped by the user: {name} was not started. " + _AFTER_A_STOP + "]"
_NOT_RUN_STOPPED = "Not run: you stopped Atlas."
# A correction cut the call that made them short (Hermes's "User sent a new message").
_CANCELLED_FOR_CORRECTION = (
    "[Tool execution cancelled — {name} was skipped. The user sent a new message]"
)
_NOT_RUN_CORRECTED = "Not run: you sent a correction."
# The engine stopped between a model call and the calls it made (a restart yield): the next
# engine's run reads these and makes the calls again if they are still needed.
RESTARTED = (
    "[Atlas restarted before this step ran: {name} did not run. "
    "Run it again if it is still needed.]"
)
NOT_RUN_RESTARTED = "Not run: Atlas restarted."
# A call before these parked the run behind other work on an Open item or thread
# (`ToolOutcome.parks`): the run that carries on after it reads these and makes the calls again if
# they are still needed.
PARKED = (
    "[Waiting for other work of Atlas: {name} did not run. Run it again if it is still needed.]"
)
NOT_RUN_PARKED = "Not run: waiting for other work of Atlas."


def stop(run: "RunContext", cut: SoFar, usage: Usage) -> list[RunEvent]:
    """End a stopped run: save what the model call it cut short finished (nothing, when the
    stop came between calls) as the reply's last message, marked interrupted, and answer each
    call kept with it as cancelled."""
    if run.tool_context.task and not tasks.same_execution(run.connection, run.tool_context.task):
        return [MessageComplete("interrupted", "", usage=usage)]
    stopped = cut.kept()
    with transaction(run.connection):
        add_message(
            run.connection,
            run.session_id,
            kept(run, stopped),
            now=run.now(),
            task_id=run.tool_context.task.id if run.tool_context.task else None,
        )
        events = not_run(run, stopped.tool_calls, CANCELLED)
    return [*events, MessageComplete("interrupted", cut.text, usage=usage)]


def cut_short(run: "RunContext", cut: SoFar) -> list[RunEvent]:
    """Keep what a model call a correction cut short finished, as a stop does: its words and
    calls, marked interrupted, each call answered as not run. A call that finished nothing
    leaves nothing behind."""
    if run.tool_context.task and not tasks.same_execution(run.connection, run.tool_context.task):
        return []
    finished = cut.kept()
    if not finished.content and not finished.tool_calls:
        return []
    with transaction(run.connection):
        add_message(
            run.connection,
            run.session_id,
            kept(run, finished),
            now=run.now(),
            task_id=run.tool_context.task.id if run.tool_context.task else None,
        )
        return not_run(
            run, finished.tool_calls, _CANCELLED_FOR_CORRECTION, summary=_NOT_RUN_CORRECTED
        )


def not_run(
    run: "RunContext",
    calls: Sequence[ToolCall],
    wording: str,
    *,
    summary: str = _NOT_RUN_STOPPED,
) -> list[RunEvent]:
    """Answer calls a stop, a correction or a restart kept from running, and report each as a step
    that failed."""
    events: list[RunEvent] = []
    for index, call in enumerate(calls):
        # What comes next after a stop is said once, with the first call kept from running.
        said = wording if index == 0 else wording.replace(" " + _AFTER_A_STOP, "")
        outcome = ToolOutcome(said.replace("{name}", call.name), False, summary)
        save_result(run, call, outcome)
        events += [
            tool_start(call, at=run.now()),
            ToolComplete(
                call.call_id,
                concrete_call(call.name, call.arguments)[0],
                outcome.ok,
                outcome.summary,
                at=run.now(),
            ),
        ]
    return events


def kept(run: "RunContext", message: Message) -> Message:
    """What a model call wrote, as stored: private in a run that talks through SendToUser."""
    if not run.speaks:
        return message
    return replace(message, display_metadata=replace(message.display_metadata, private=True))
