"""What the Screen of Atlas's Chrome needs of a task's Chrome: where to connect beside
browser-use, which tab Atlas works in and the layout it works at, and moving Atlas to the tab the
user left (docs/adr/2026-12-07-the-screen-shows-atlas-chrome-live-and-take-over-happens-in-it.md).
"""

from collections.abc import Awaitable, Callable

from browser_use.browser.events import SwitchTabEvent

from cloud_computer.browser_session_state import open_tabs
from cloud_computer.browser_startup import ReadySession
from cloud_computer.chrome import Chrome


class BrowserScreen:
    def __init__(
        self,
        chrome: Chrome,
        session: Callable[[], ReadySession | None],
        parked: Callable[[], set[str]],
        dispatch: Callable[[ReadySession, object], Awaitable[object]],
    ) -> None:
        self._chrome = chrome
        self._session = session
        self._parked = parked
        self._dispatch = dispatch

    @property
    def devtools_socket(self) -> str:
        """Chrome's browser-wide remote-control socket ("" before it starts)."""
        return self._chrome.browser_socket

    @property
    def front_tab(self) -> str | None:
        """The tab Atlas works in; None before Chrome starts."""
        session = self._session()
        return session.agent_focus_target_id if session else None

    @property
    def layout(self) -> tuple[int, int, float] | None:
        """The width, height and pixel ratio browser-use lays Atlas's pages out at, None when the
        page takes the window's own size."""
        session = self._session()
        profile = session.browser_profile if session else None
        if profile is None or profile.no_viewport or profile.viewport is None:
            return None
        return profile.viewport.width, profile.viewport.height, profile.device_scale_factor or 1.0

    async def bring_to_front(self, target_id: str) -> None:
        """Atlas works in tab `target_id` from now on, unless it is parked, gone or already
        Atlas's."""
        session = self._session()
        if (
            session is None
            or target_id == session.agent_focus_target_id
            or target_id in self._parked()
            or target_id not in {target for target, _ in await open_tabs(session)}
        ):
            return
        await self._dispatch(session, SwitchTabEvent(target_id=target_id))


async def front_tab_in_front(session: ReadySession) -> None:
    """Chrome can open its window on another tab than the one browser-use works in."""
    if focus := session.agent_focus_target_id:
        await session.cdp_client.send.Target.activateTarget(params={"targetId": focus})
