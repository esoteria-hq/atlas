"""The private page check before Hand back, and the task tabs' frozen or visible lifecycle."""

import asyncio
import contextlib
from collections.abc import Awaitable, Callable
from typing import Literal

from browser_use.actor.page import Page as TargetPage
from browser_use.browser.events import SwitchTabEvent, TabCreatedEvent
from cdp_use.cdp.target.types import TargetInfo

from cloud_computer.browser_errors import BrowserRefusal, PageStuck
from cloud_computer.browser_startup import ReadySession as BrowserSession
from cloud_computer.contracts import Tab
from cloud_computer.credentials import within

ANSWER_SECONDS = 2.0


async def private_page(session: BrowserSession, give_up_after: float) -> TargetPage:
    """Reattach a lost driver before private validation; never repeat a website action."""
    try:
        async with within(give_up_after):
            page = await session.get_current_page()
            if page is None:
                await session.reconnect_existing()
                page = await session.get_current_page()
            if page is None:
                raise PageStuck("Chrome has no page to verify. Keep control and reopen the site.")
            return page
    except BrowserRefusal:
        raise
    except Exception as error:
        raise PageStuck(
            "Chrome's connection could not be restored. You still have control; "
            "try Hand back again after the browser reconnects."
        ) from error


async def set_pages_state(
    session: BrowserSession | None,
    state: Literal["frozen", "active"],
    open_tabs: Callable[[], Awaitable[list[tuple[str, TargetInfo]]]],
) -> None:
    """Freeze or thaw every open tab through Chrome's page lifecycle: a frozen page runs no
    scripts and draws nothing until it is thawed, and thawing brings the task's tab back to
    the front. Best effort for each tab, and bounded."""
    if session is None:
        return
    with contextlib.suppress(Exception):
        async with asyncio.timeout(ANSWER_SECONDS * 3):
            for target_id, _ in await open_tabs():
                with contextlib.suppress(Exception):
                    page_session = await TargetPage(session, target_id).session_id
                    await session.cdp_client.send.Page.setWebLifecycleState(
                        params={"state": state}, session_id=page_session
                    )
            focus = session.agent_focus_target_id
            if state == "active" and focus:
                await shown_again(session, focus)


async def shown_again(session: BrowserSession, target_id: str) -> None:
    """A thawed page runs as if hidden (timers once a second, nothing drawn) even in front;
    only its window being shown again makes it visible (measured on the cloud computer's
    own Chromium, 2026-10-21), so its window is minimized and restored."""
    send = session.cdp_client.send
    window = (await send.Browser.getWindowForTarget(params={"targetId": target_id}))["windowId"]
    await send.Browser.setWindowBounds(
        params={"windowId": window, "bounds": {"windowState": "minimized"}}
    )
    await send.Browser.setWindowBounds(
        params={"windowId": window, "bounds": {"windowState": "normal"}}
    )
    await send.Target.activateTarget(params={"targetId": target_id})


async def open_tabs(session: BrowserSession) -> list[tuple[str, TargetInfo]]:
    """Current Chrome target metadata, retaining the driver's tab ordering."""
    targets = await session.cdp_client.send.Target.getTargets()
    open_now = {info["targetId"]: info for info in targets["targetInfos"] if info["type"] == "page"}
    return [
        (tab.target_id, open_now[tab.target_id])
        for tab in await session.get_tabs()
        if tab.target_id in open_now
    ]


async def fresh_tab(
    session: BrowserSession,
    dispatch: Callable[[BrowserSession, object], Awaitable[object]],
) -> None:
    """Create and focus a real fresh target, including from a current blank tab."""
    target = await session._cdp_create_new_page("about:blank")  # pyright: ignore[reportPrivateUsage] - browser_use opens a blank target only through this private call
    await dispatch(session, TabCreatedEvent(target_id=target, url="about:blank"))
    await dispatch(session, SwitchTabEvent(target_id=target))


async def tabs(session: BrowserSession) -> list[Tab]:
    """Number live tabs in the driver order with the current focus marked."""
    current = session.agent_focus_target_id
    return [
        Tab(tab=number, url=info["url"], title=info["title"], current=target == current)
        for number, (target, info) in enumerate(await open_tabs(session), start=1)
    ]


async def target_ids(session: BrowserSession) -> set[str]:
    """The live target identities used to refuse stale parked pages."""
    return {target for target, _ in await open_tabs(session)}
