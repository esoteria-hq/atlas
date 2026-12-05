"""A run's turn on the user's own Claude or ChatGPT plan that met the plan's usage limit
(`claude_turns`, `codex_turns`), or on their own key whose free tier's allowance for the day is
used up (`model_errors.UsedUpUntil`, the loop): work nobody is waiting on (a routine's run, a
Wake-up, the Round's, a Subagent, the Coordinator, a turn of Atlas's own in a chat such as a
Comeback) waits
for the plan to reset and carries on by itself, as work waits out a busy model
(`task_progress.wait_for_plan`); the user's own chat turn or Compose press ends saying the plan is
at its limit, since they are there to send it again."""

from typing import TYPE_CHECKING

from atlas.harness.events import MessageComplete
from atlas.store import task_progress
from atlas.store.usage import Usage

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext


def waits(run: "RunContext", total: Usage, resets_at: float | None) -> MessageComplete | None:
    """The run's ending when its task now waits for the plan to reset at `resets_at` (Unix seconds,
    None when the plan didn't say): a yield its task carries on from, nothing it did lost or done
    again. None when the turn ends saying so instead: the user's own turn, or a task that no longer
    owns its run."""
    task, of = run.tool_context.task, run.tool_context.run
    if (
        task is None
        or (task.trigger in task_progress.SOMEONE_WAITING and of.users_words)
        or of.in_compose
        or not task_progress.wait_for_plan(run.connection, task, now=run.now(), resets_at=resets_at)
    ):
        return None
    return MessageComplete("yielded", "", usage=total, retry_after=run.now())
