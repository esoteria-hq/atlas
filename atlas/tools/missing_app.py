"""A draft through an app the user hasn't connected puts up that app's Connect card itself, as
Grok Bot's InstallPlugin emits its own connect card: "its connect card is the ask"
(~/code/atlas-studies/grokbot/skills/managed/add-connector/SKILL.md:18,24). In a chat, a
DraftExternalMessage email with no mailbox, or a Slack message with no workspace, asks with the
card AskToConnect makes (`ask_to_connect`) and ends the run, rather than refusing for the model
to offer the connection in words (A34, A37, A59, E102). Where the user named no app and several
this server offers do the work (Google and Microsoft for mail), no card goes up: the model asks
which in one question first, as Grok Bot asks "only when the user named no service and several
plugins fit (Gmail or Outlook, ...)" (SKILL.md:18)."""

import json
import re

from atlas.apps import switched_off
from atlas.config import finance_switched_on
from atlas.connections.reach import does, products_of, providers_doing
from atlas.native_connectors import native_connector
from atlas.store import task_directions
from atlas.store.connections import PROVIDER_NAMES, list_connections
from atlas.tools import connectable_apps
from atlas.tools.ask_to_connect import ask_to_connect
from atlas.tools.registry import JsonObject, ToolContext

# The kind of work each draft platform needs a connection for; a text needs a Mac instead.
_KIND = {"email": "mail", "slack": "slack"}
# What the draft needs the app for, as the card says it, and what is missing, as the model hears.
_WHY = {"email": "to draft your email", "slack": "to draft your Slack message"}
_MISSING = {"email": "No email account", "slack": "No Slack workspace"}


def connect_card_instead(context: ToolContext, platform: str) -> str | None:
    """In a chat, when no connection does `platform`'s work, what the draft gives instead: the
    Connect card this call makes for the app the user named, or else for the one app the
    Connectors page offers that does it; with several offered and none named, the apps to ask
    the user to pick from, and no card. None when one is connected, outside a chat, or when no
    app that does it can be connected here."""
    kind = _KIND.get(platform)
    if kind is None or context.trigger != "chat" or _served(context, kind):
        return None
    doing = providers_doing(kind)
    named = [each for each in doing if _named_by_user(context, each, kind)]
    offered = [each for each in doing if connectable_apps.offered(context, each)]
    if len(named) == 1:
        provider = named[0]
    elif len(offered) == 1:
        provider = offered[0]
    elif offered:
        return _which(platform, kind, offered)
    else:
        return None
    asked = json.loads(ask_to_connect({"connector": provider, "why": _WHY[platform]}, context))
    if not asked.get("connect_card"):
        return json.dumps(asked, ensure_ascii=False)
    name = PROVIDER_NAMES.get(provider, provider)
    return json.dumps(
        {
            "connect_card": asked["connect_card"],
            "message": (
                f"{_MISSING[platform]} is connected, so a Connect card for {name} now asks the "
                "user; the draft is made once they connect it."
            ),
        },
        ensure_ascii=False,
    )


def made_a_connect_card(result: dict[str, object]) -> bool:
    """Whether a call's result says it put up a Connect card, which ends the run."""
    return bool(result.get("connect_card"))


def _which(platform: str, kind: str, offered: list[str]) -> str:
    """The draft's answer when several offered apps do the work and the user named none."""
    options: list[JsonObject] = [
        {
            "connector": each,
            "name": PROVIDER_NAMES.get(each, each),
            "product": products_of(each)[kind],
        }
        for each in offered
    ]
    choices = " or ".join(f"{each['name']} ({each['product']})" for each in options)
    return json.dumps(
        {
            "connect_card": None,
            "message": f"{_MISSING[platform]} is connected, and {choices} can connect one.",
            "next": "Send the draft's words first, then ask the user which in one question "
            "widget (SendToUser, type widget) with these as its options. When they pick one, "
            "AskToConnect it; the draft is made once it is connected.",
            "options": options,
        },
        ensure_ascii=False,
    )


def _named_by_user(context: ToolContext, provider: str, kind: str) -> bool:
    """Whether the user's own words in this task name `provider` for `kind`: its name, its tile's
    ("Microsoft 365") or its product for that work ("Outlook")."""
    if context.task is None:
        return False
    connector = native_connector(provider)
    names = {
        PROVIDER_NAMES.get(provider, provider),
        products_of(provider).get(kind, ""),
        (connector.tile.name if connector and connector.tile else None) or "",
    } - {""}
    said = " ".join(task_directions.rep_instructions(context.database, context.task))
    return any(re.search(rf"\b{re.escape(name)}\b", said, re.IGNORECASE) for name in names)


def _served(context: ToolContext, kind: str) -> bool:
    """Whether a connection of the user's does `kind` of work (any state: one that needs signing
    in again is still theirs, and its own refusal says to reconnect)."""
    return any(
        does(each, kind)
        and switched_off(each.provider) is None
        and finance_switched_on(each.provider)
        for each in list_connections(context.database)
    )
