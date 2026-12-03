"""Asking first to use an app on the user's computer (GLOSSARY: App permission card;
.scratch/card-parity/issues/13-mac-app-permission.md): a request's
first `mac_app_*` call that sees into an app or acts in it, for an app the user doesn't always
allow, raises "Let Atlas use Notes on your Mac?" ("on your PC" on Windows) in the request's chat
and waits on it, the run
ending there. Allow lets the request use that app, Always allow every request
(`store.mac_app_grants`); the run then makes the exact call again, and Auto Review still checks
each change. Don't allow refuses the request's calls to that app. Checked at dispatch before
Auto Review (`action_decision.before_a_call`)."""

import json
from typing import cast

from atlas.store import action_reviews, mac_app_grants, tasks
from atlas.store.approvals import create_card
from atlas.store.mac_app_grants import MAC_APP_CARD
from atlas.tools.action_decision.decision import Refused, WaitsOnCard
from atlas.tools.mac_app_steps import answered, on_a_pc
from atlas.tools.registry import JsonObject, ToolContext

# The calls that see into one app (named by its pid) or act in it; listing the running apps,
# finding one, asking about macOS's permissions and waiting don't.
USES_AN_APP = frozenset(
    {
        "ReadMacAppState",
        "LookAtMacApp",
        "ClickInMacApp",
        "DragInMacApp",
        "HoverInMacApp",
        "ScrollInMacApp",
        "PressKeyInMacApp",
        "TypeInMacApp",
        "SetMacAppValue",
        "PerformMacAppAction",
    }
)
# What a card asking to use an app names as where it acts, by the computer's platform.
_COMPUTER = {"macos": "Mac", "windows": "PC"}
# The key the model reads a raised card's result by (`registry._ends_run`).
ASKED = "app_permission"

FIND_IT_FIRST = (
    "Find the app with ListMacApps or FindMacApp first, so Atlas knows which app this pid "
    "is before using it. If you already found it, update Atlas on that computer."
)
NOT_ALLOWED = (
    "The user didn't allow Atlas to use {app} on their computer. Don't retry it; do the job "
    "another way or ask what they'd like."
)
_ASKING = (
    "Nothing was done in {app} yet: the user is asked on a card in their chat whether Atlas may "
    "use {app} on their computer. Your run ends here; you're woken with their answer, and on "
    "Allow you make this exact call again."
)
_STILL_WAITING = (
    "The user hasn't answered whether Atlas may use {app} on their computer yet, so nothing was "
    "done. End your run now; you're woken with their answer."
)


def title(app: str, platform: object = "macos") -> str:
    """The card's question, on the platform its card names (a card made before it named one asked
    about a Mac)."""
    return f"Let Atlas use {app} on your {_COMPUTER.get(str(platform), 'Mac')}?"


def summary(app: str) -> str:
    """The line under it."""
    return f"Atlas can see {app} and click and type in it"


def asked(name: str, parsed: JsonObject, context: ToolContext) -> WaitsOnCard | Refused | None:
    """What is said in the call's place while its app isn't allowed for this request: the card
    asking for it, or the wait on that card, either of which ends the run and names the app, not
    the call; or the refusal of a pid not known yet, or of the user's Don't allow. None when it
    may go on."""
    pid = parsed.get("pid")
    task = context.task
    if name not in USES_AN_APP or task is None or not isinstance(pid, int):
        return None
    found = app_of(pid, context)
    if found is None:
        return Refused.because(FIND_IT_FIRST)
    app, bundle_id = found
    database = context.database
    if mac_app_grants.always_allowed(database, bundle_id):
        return None
    turn = tasks.root(database, task)
    request = [each.id for each in tasks.with_subagents(database, turn.id)]
    said = mac_app_grants.in_request(database, request, bundle_id)
    if said == "allowed":
        return None
    if said == "not_allowed":
        return Refused.because(NOT_ALLOWED.format(app=app), category="denied")
    if said == "waiting":
        waiting = json.dumps({ASKED: "waiting", "message": _STILL_WAITING.format(app=app)})
        return WaitsOnCard(waiting, None, ends_run=True, takes_heading=False)
    platform = "windows" if on_a_pc(context) else "macos"
    card = create_card(
        database,
        session_id=turn.session_id,
        tool_call_id=context.tool_call_id,
        connection_id=None,
        account=f"Your {_COMPUTER[platform]}",
        kind=MAC_APP_CARD,
        payload={
            "tool": name,
            "arguments": parsed,
            "app": app,
            "bundle_id": bundle_id,
            "platform": platform,
        },
        summary=summary(app),
        now=context.clock().timestamp(),
    )
    action_reviews.bind(database, card.id, task)
    output = json.dumps(
        {"approval_id": card.id, ASKED: "asked", "message": _ASKING.format(app=app)},
        ensure_ascii=False,
    )
    return WaitsOnCard(output, card.id, ends_run=True, takes_heading=False)


def app_of(pid: int, context: ToolContext) -> tuple[str, str] | None:
    """The name and bundle id of the app `pid` is, as the task's latest app call that named it
    said; None when none did."""
    for _, said in reversed(answered(context)):
        listed = cast(list[JsonObject], said.get("apps") or [])
        one = said.get("app")
        for app in [*listed, *([cast(JsonObject, one)] if isinstance(one, dict) else [])]:
            if (
                app.get("pid") == pid
                and isinstance(app.get("bundle_id"), str)
                and app.get("checks_bundle_id") is True
            ):
                return str(app.get("name") or app["bundle_id"]), str(app["bundle_id"])
    return None
