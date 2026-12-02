"""The scope check a call passes under its task before it acts (`within_scope`): the gate
(`ToolContext.authorize`, `request_scope.check`: code, never a model) says whether the task still
owns its run, and a call it lets go carries a guard that stops each request once that changes or
the user's directions do. Dispatch asks it for every call `tool_effects.scope_checked` names
(`before_a_call`), and a tool whose calls change something only sometimes asks it for those
calls alone. It never decides whether the call waits on a card: that is the tool's and the
level's."""

from dataclasses import replace

from atlas.authority import AuthorityChanged
from atlas.store import allowances, task_directions, tasks
from atlas.tools.tool_context import JsonObject, ToolContext


async def within_scope(name: str, args: JsonObject, context: ToolContext) -> ToolContext | str:
    """For a call of `name` with `args` under a task: `context` with a guard that stops each
    request once the task no longer owns its run or the user's directions changed, when the gate
    lets it go ahead; else why not, for the model. Outside a task, or carrying out a card the user
    decided, `context` as it is."""
    task = context.task
    if task is None or context.run.decided_card:
        return context
    if context.authorize is None:
        return "Requested scope cannot be checked outside the executor."
    refused = await context.authorize(name, args, context)
    if isinstance(refused, str):
        return refused
    root = allowances.root_task(context.database, task.id)
    granted = task_directions.rep_instructions(context.database, root)

    prior_guard = context.authority_guard

    def guard() -> None:
        if prior_guard:
            prior_guard()
        if not tasks.owned(
            context.database, task, now=context.clock().timestamp()
        ) or granted != task_directions.rep_instructions(context.database, root):
            raise AuthorityChanged("The requested scope changed or stopped before dispatch.")

    return replace(context, authority_guard=guard)
