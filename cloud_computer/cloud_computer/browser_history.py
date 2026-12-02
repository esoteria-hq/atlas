"""Going back, forward or refreshing in a task's tab in front, and where that would land, read
from the tab's own history before it moves: a site the user holds with Take over refuses that
move like any other page Atlas opens there (`site_holds`)."""

from collections.abc import Awaitable, Callable, Sequence
from typing import Any, Protocol, cast

from browser_use.browser.events import GoBackEvent, GoForwardEvent, RefreshEvent
from browser_use.browser.session import BrowserSession

from cloud_computer.browser_errors import NotAllowed

_MOVES = {"back": GoBackEvent, "forward": GoForwardEvent, "refresh": RefreshEvent}


class Observed(Protocol):
    def clear(self) -> None: ...


def history_move[S: BrowserSession](
    action: str,
    dispatched: Callable[[S, object], Awaitable[object]],
    observed: Sequence[Observed],
) -> Callable[[S], Awaitable[None]]:
    """The input that goes `action` ("back", "forward" or "refresh") in the tab in front;
    NotAllowed for anything else. Going forward or refreshing clears what was `observed` of the
    page first; going back keeps it."""
    if action not in _MOVES:
        raise NotAllowed("Choose back, forward or refresh.")

    async def move(session: S) -> None:
        if action != "back":
            for each in observed:
                each.clear()
        await dispatched(session, _MOVES[action]())

    return move


async def landing_url(session: BrowserSession, action: str) -> str:
    """The address `action` ("back", "forward" or "refresh") would open in the tab in front; ""
    when its history holds no such page."""
    cdp = await session.get_or_create_cdp_session(focus=False)
    history = cast(
        dict[str, Any],
        await session.cdp_client.send.Page.getNavigationHistory(session_id=cdp.session_id),
    )
    entries = cast(list[dict[str, Any]], history.get("entries", []))
    step = {"back": -1, "forward": 1}.get(action, 0)
    at = int(history.get("currentIndex", -1)) + step
    return str(entries[at].get("url", "")) if 0 <= at < len(entries) else ""
