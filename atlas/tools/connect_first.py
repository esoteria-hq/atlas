"""Connections before the browser: Atlas reads an app through its connection, never by having the
user sign in to its site. When work would hand the user the cloud computer's Screen (Take over),
or leave a login card, on a page of an app Atlas can connect (`atlas.app_sites`) that the user
hasn't connected or must reconnect, it asks for the connection instead, in chat with AskToConnect
and in work nobody watches with its stuck card's Connect. Live 2026-11-07 an Open item's check
opened a private GitHub repository signed out, met "Page not found", and asked the user to Take
over, while GitHub was one Connect away. Grok Bot: "The browser is only for services with no
connector ... A needsGrant or needsAuth row is a connector, so authenticate it instead, and never
use the browser as a side door around a broken connector" (atlas-studies grokbot
prompts/real-system-prompt/snapshot-2026-10-09/system-prompt.md:52). The one rule every sign-in
door asks here: a stuck card's Take over (`proactive_result`), chat's Take over
(`cloud_computer.browser_ask_user`) and a login card (`login_card`)."""

from atlas import app_sites
from atlas.store import connections, reviewed_calls, stuck_cards, tasks
from atlas.tools.registry import ToolContext, connectable


def app_to_connect(context: ToolContext, url: str | None) -> str | None:
    """The app `url` belongs to when the user could connect it here and hasn't (or must
    reconnect it): its provider id; None for any other page, an app this server can't connect,
    or one connected and working."""
    app = app_sites.app_of(url)
    if app is None or connectable(context, app) is False:
        return None
    if stuck_cards.connector_refusal(context.database, app) is not None:
        return None
    return app


def last_page(context: ToolContext) -> str | None:
    """The page this work, its helpers included, last acted on in the cloud computer's browser."""
    if context.task is None:
        return None
    root = tasks.root(context.database, context.task)
    family = [task.id for task in tasks.with_subagents(context.database, root.id)]
    return reviewed_calls.last_url(context.database, family)


def instead_of_take_over(context: ToolContext, *, in_chat: bool) -> str | None:
    """What to do instead of Take over when the page the work is on belongs to an app the user
    can connect; None when Take over is the right fix."""
    app = app_to_connect(context, last_page(context))
    return _asked(app, in_chat=in_chat) if app else None


def instead_of_signing_in(context: ToolContext, address: str) -> str | None:
    """What to do instead of leaving a login card for `address`, in work nobody watches; None
    when the login card is the right fix."""
    app = app_to_connect(context, address)
    return _asked(app, in_chat=False) if app else None


def _asked(app: str, *, in_chat: bool) -> str:
    name = connections.PROVIDER_NAMES[app]
    known = (
        f"This page is {name}'s, and {name} has a connection the user hasn't made (or must "
        f"reconnect). Atlas reads {name} through that connection, never by having the user sign "
        "in to its site, so ask for the connection instead: "
    )
    if in_chat:
        return known + (
            f"call AskToConnect with connector {app!r}, saying in one sentence what the "
            f'remaining work needs it for ("Connect {name} so I can read why main is failing").'
        )
    return known + (
        f"publish your card with stuck_fix connect and connector {app!r}, its stuck_reason one "
        f'sentence saying what you need and why ("Connect {name} so Atlas can read why main '
        "is failing\"). Finish everything that doesn't need it first."
    )
