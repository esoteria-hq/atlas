"""Connections before the browser: Atlas reads an app through its connection, never by having the
user sign in to its site."""

from atlas import app_sites
from atlas.store import connections, reviewed_calls, stuck_cards, tasks
from atlas.tools.registry import ToolContext, connectable

_BROWSER_GUARD_WARNED: set[tuple[str, str]] = set()
_MAX_BROWSER_GUARD_WARNED = 512


def reset_browser_guard() -> None:
    """Clear remembered browser-guard warnings for test isolation."""
    _BROWSER_GUARD_WARNED.clear()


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
    if context.run_state.task is None:
        return None
    root = tasks.root(context.database, context.run_state.task)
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


def instead_of_browsing(
    context: ToolContext, url_or_text: str, *, is_url: bool = False
) -> str | None:
    """Refusal on the first attempt in a run to open or delegate browsing of an app site that is
    already connected or connectable; None on retry or for other sites."""
    if is_url:
        matched = app_sites.app_of(url_or_text)
        candidates: tuple[str, ...] = (matched,) if matched is not None else ()
    else:
        candidates = app_sites.apps_in_text(url_or_text)
    if not candidates:
        return None
    existing = connections.list_connections(context.database)
    chosen: tuple[str, bool] | None = None
    for app in candidates:
        if any(each.provider == app and each.state == "connected" for each in existing):
            chosen = (app, True)
            break
        if (
            connectable(context, app) is not False
            and stuck_cards.connector_refusal(context.database, app) is None
        ):
            chosen = (app, False)
            break
    if chosen is None:
        return None
    app, connected = chosen
    key = (_run_key(context), app)
    if key in _BROWSER_GUARD_WARNED:
        return None
    if len(_BROWSER_GUARD_WARNED) >= _MAX_BROWSER_GUARD_WARNED:
        _BROWSER_GUARD_WARNED.clear()
    _BROWSER_GUARD_WARNED.add(key)
    return _browsing_refusal(app, connected=connected, in_chat=_in_chat(context))


def _run_key(context: ToolContext) -> str:
    if context.run_state.task is None:
        return f"session:{context.session_id}"
    return tasks.root(context.database, context.run_state.task).id


def _in_chat(context: ToolContext) -> bool:
    if context.run_state.task is not None:
        return context.run.in_chat
    return context.run_state.trigger == "chat"


def _browsing_refusal(app: str, *, connected: bool, in_chat: bool) -> str:
    name = connections.PROVIDER_NAMES[app]
    if connected:
        return (
            f"{name} is already connected: use its connector tools (GetDynamicTools and "
            "CallDynamicTool) instead of the browser. If the browser is truly needed for "
            "something the API cannot do, try again and this call will proceed."
        )
    if in_chat:
        return (
            f"{name} has a connector that isn't connected yet (or needs reconnecting): ask for "
            f"it with AskToConnect (connector {app!r}) instead of opening its website. If "
            "browser access is genuinely required, try again and this call will proceed."
        )
    return (
        f"{name} has a connector that isn't connected yet (or needs reconnecting): ask for it "
        f"with stuck_fix connect (connector {app!r}) instead of opening its website. If browser "
        "access is genuinely required, try again and this call will proceed."
    )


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
