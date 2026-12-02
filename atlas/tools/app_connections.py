"""Which of the user's connections an app call reaches (`app_connection`): the one it names, else
their only one, and only where this run may reach it (`may_reach`: an app reached only when the user
asks, as Canva's terms say, outside a run they asked for or a routine naming it, never), and an
action run only when the user asks for it (`unasked`: GitHub's merge) likewise. And the
account and action a `RunAppAction` call is (`AppCall`), which the permission gate finds once for
the handler (`call_targets`)."""

import json
import re

from atlas.apps import App, AppShelf
from atlas.connections.reach import NotConnected, Reach, named_by
from atlas.sales_apps import discoverable_app, every_app
from atlas.store import execution_cards, tasks
from atlas.tools import app_results, custom_mcp
from atlas.tools.arguments import text
from atlas.tools.call_targets import CallAction, ConnectorAction
from atlas.tools.connected import acting, reachable_from
from atlas.tools.connector_actions import app_action
from atlas.tools.registry import JsonObject, ToolContext

# Where an instruction starts in a routine's instruction: the start of the text, of a sentence or
# of a clause, after "and", "then" or "please". Words after "never", "don't", "until", "when it's"
# or "ready to" aren't an instruction to do it (Grok Bot's Auto Review: only an explicit ask of
# that action authorizes it, and a later stop withdraws it).
_INSTRUCTION_STARTS = r"(?:^|[.;:,!?\n]|\b(?:and|then|please)\b)\s*(?:(?:and|then|please)\s+)*"

# The Connectors page's shelves, as the user reads them.
SHELVES: dict[AppShelf, str] = {
    "finance": "Finance",
    "crm": "CRM",
    "find_people": "Find people",
    "research": "Research",
    "outreach": "Outreach",
    "automation": "Automation",
    "mail_and_calendar": "Mail and calendar",
    "docs": "Documents",
    "projects": "Projects and tasks",
    "code": "Code",
}


class AppRefused(Exception):
    """The call can't be made as asked; the message tells the model why."""


class AppCall:
    """The account and action a RunAppAction call is: an app's own action in the connection the
    call names (`app_connection`), or a custom MCP server's tool in the connection it names
    (`custom_mcp.chosen_connection`); none when either can't be found, and the handler says why
    in its own words."""

    async def calls(
        self, name: str, args: JsonObject, context: ToolContext
    ) -> list[CallAction] | str:
        found = self._call(args, context)
        return [found] if found else []

    def _call(self, args: JsonObject, context: ToolContext) -> CallAction | None:
        # Trimmed as the handler trims them, so a padded name can't miss the user's level.
        named = text(args, "app")
        action = text(args, "action")
        if named is None or action is None:
            return None
        if custom_mcp.matches(named, context):
            try:
                chosen = custom_mcp.chosen_connection(args, context)
            except ValueError:
                return None
            return CallAction(chosen.id, ConnectorAction(action, action, "changes"))
        app = next((a for a in every_app() if named.casefold() in (a.id, a.name.casefold())), None)
        if app is None:
            return None
        try:
            reach = app_connection(context, app, text(args, "connection"))
        except (NotConnected, AppRefused):  # the tool says why in its own words
            return None
        found = app_action(app, action, "")
        return CallAction(reach.connection.id, found) if found else None


def app_connection(context: ToolContext, app: App, named: str | None) -> Reach:
    """The user's connection to `app` that `named` names (its id, or its account when only one
    has it), else their only one. Raises NotConnected, naming the connections when there are
    several and none was named."""
    reaches = [
        r
        for r in acting(context, reachable_from(context, "apps"))
        if r.connection.provider == app.id
    ]
    if reaches and not (reaches := [r for r in reaches if may_reach(context, r)]):
        raise AppRefused(not_asked(app))
    if not reaches:
        raise NotConnected(
            f"{app.name} isn't connected. Ask the user to connect it on the Connectors page, under"
            f" {SHELVES[app.shelf]}."
        )
    listed = ", ".join(_listed(r) for r in reaches)
    if named is None:
        if len(reaches) == 1:
            return reaches[0]
        raise NotConnected(
            f"The user has {len(reaches)} {app.name} connections. Ask which, then name it as"
            f" connection: {listed}."
        )
    by_id = [r for r in reaches if r.connection.id == named]
    by_account = [r for r in reaches if named_by(r, named, r.connection.name, _listed(r))]
    if by_id or len(by_account) == 1:
        return (by_id or by_account)[0]
    if by_account:
        raise NotConnected(f"Several {app.name} connections are {named}; name one by id: {listed}.")
    raise NotConnected(f"{named} isn't connected at {app.name}. Connected: {listed}.")


def may_reach(context: ToolContext, reach: Reach) -> bool:
    """Whether this run may reach the connection: any, but an app reached only when asked (its
    terms keep scheduled reads the user's choice, never on by default) only in work the user asked
    for (or Atlas finishing it), or in a run of a routine the user saved whose instruction names
    the app; never a built-in brief or work Atlas started itself."""
    app = discoverable_app(reach.connection.provider)
    if app is None or not app.reached_when_asked:
        return True
    return asked_for(context, re.compile(rf"\b{re.escape(app.name)}\b", re.IGNORECASE))


def asked_for(context: ToolContext, said: re.Pattern[str]) -> bool:
    """Whether the user asked for this run's work: work they asked for (or Atlas finishing it),
    or a run of a routine they saved whose instruction `said` finds; never a Round, a Wake-up, a
    built-in brief or other work Atlas started itself."""
    if context.task is None:
        return context.trigger in {"chat", "compose"}
    root = tasks.root(context.database, context.task)
    started = execution_cards.origin(context.database, root.id).origin
    if started in {"user_request", "task_continuation"}:
        return True
    card = execution_cards.find(context.database, root.id)
    instruction = str(json.loads(card.definition_json).get("instruction") or "") if card else ""
    return started == "routine" and said.search(instruction) is not None


def instructed(words: str) -> re.Pattern[str]:
    """`words` (a pattern, any case) as an instruction to do it: where an instruction starts, as
    a whole word not run on with a hyphen, so "merge it" and "and merge" count, and "never merge",
    "until merged", "merge-ready" and "ready to merge" don't."""
    return re.compile(rf"{_INSTRUCTION_STARTS}(?:{words})\b(?!-)", re.IGNORECASE)


def not_asked(app: App) -> str:
    return (
        f"Not run: Atlas reaches {app.name} only when the user asks, or in a routine they"
        f" set up that names their {app.name}. Nothing was sent. Leave it for the user to ask"
        " in Atlas's chat."
    )


def unasked(context: ToolContext, app: App, action: str) -> str | None:
    """Why `action` isn't run here: an action of `app` run only when the user asks for it
    (`App.asked_only`), in work they didn't ask for it in; else None. A card the user decided
    is their ask."""
    said = dict(app.asked_only).get(action)
    if said is None or context.run.decided_card or asked_for(context, instructed(said)):
        return None
    return (
        f"Not run: Atlas runs {app.name}'s {action} only when the user asks for it, or in a"
        " routine they set up that says to. Nothing was sent. Leave it for the user to do or to"
        " ask for in Atlas's chat."
    )


def _listed(reach: Reach) -> str:
    """A connection as the model reads it in a refusal: `account (connection id)`."""
    return f"{app_results.account(reach)} ({reach.connection.id})"
