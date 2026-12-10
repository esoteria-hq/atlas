"""A run's turn that met the usage limit of the user's own plan or free tier."""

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
    task, of = run.tool_context.run_state.task, run.tool_context.run
    if (
        task is None
        or (task.trigger in task_progress.SOMEONE_WAITING and of.users_words)
        or of.in_compose
        or not task_progress.wait_for_plan(run.connection, task, now=run.now(), resets_at=resets_at)
    ):
        return None
    return MessageComplete("yielded", "", usage=total, retry_after=run.now())
