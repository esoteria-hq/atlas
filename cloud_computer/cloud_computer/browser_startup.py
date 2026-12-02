"""Owned Chrome readiness, SDK event processing, tab focus/closure and shutdown."""

import asyncio
import contextlib
import time
from pathlib import Path
from typing import Any, cast

from browser_use import BrowserProfile, BrowserSession
from browser_use.browser._cdp_timeout import TimeoutWrappedCDPClient
from browser_use.browser.session import CDPSession
from browser_use.browser.session_manager import SessionManager
from browser_use.dom.serializer.clickable_elements import (  # pyright: ignore[reportMissingTypeStubs] - browser_use ships no type stubs
    ClickableElementDetector,
)
from browser_use.dom.views import (  # pyright: ignore[reportMissingTypeStubs] - browser_use ships no type stubs
    EnhancedDOMTreeNode,
)
from bubus import EventBus  # pyright: ignore[reportMissingTypeStubs] - bubus ships no type stubs
from cdp_use.cdp.target.types import TargetID
from pydantic import Field, PrivateAttr

from cloud_computer.async_cleanup import finish_cleanup as finish_cleanup
from cloud_computer.browser_dialogs import Dialogs
from cloud_computer.browser_errors import PageStuck, refuse_failed_action
from cloud_computer.browser_events import RequestEventBus
from cloud_computer.held_fills import HeldFills

_ATTACH_SECONDS = 30.0

_interactive = ClickableElementDetector.is_interactive


def _interactive_or_draggable(node: EnhancedDOMTreeNode) -> bool:
    """browser-use's rule for what gets a number on the page, and an element the page made
    draggable: it is worked by dragging (DragElement), so it needs a number like anything
    clickable (sweep prompt N05: the-internet's drag-and-drop columns had none)."""
    return (node.attributes or {}).get("draggable") == "true" or _interactive(node)


ClickableElementDetector.is_interactive = staticmethod(_interactive_or_draggable)


class ReadySession(BrowserSession):
    """Keep the driver's focus and monitoring checks; never retry a page action."""

    event_bus: EventBus = Field(default_factory=RequestEventBus)
    _dialogs: Dialogs = PrivateAttr()
    _held_fills: HeldFills = PrivateAttr(default_factory=HeldFills)
    _previous_page: str | None = PrivateAttr(default=None)

    @property
    def dialogs(self) -> Dialogs:
        return self._dialogs

    @property
    def held_fills(self) -> HeldFills:
        """The values private fills typed that this Chrome's pages may still hold."""
        return self._held_fills

    async def attach_all_watchdogs(self) -> None:
        """Install owned dialog handling and drop the SDK's post-click wait for a download to
        start: the action's settling waits out a download that began (`browser_settle`), and the
        task transfer observer owns completion beyond the action response. This private adapter
        is tied to the pinned SDK; it never retries input or extends an action deadline.
        """
        await super().attach_all_watchdogs()
        self.dialogs.attach()
        watchdog = cast(Any, self._default_action_watchdog)
        if watchdog is None or getattr(watchdog, "atlas_download_wait", False):
            return
        original = watchdog._execute_click_with_download_detection

        async def brief_download_wait(
            click_coro: Any,
            download_start_timeout: float = 0.5,
            download_complete_timeout: float = 30.0,
        ) -> Any:
            return await original(
                click_coro,
                download_start_timeout=0,
                download_complete_timeout=min(download_complete_timeout, 0.25),
            )

        object.__setattr__(watchdog, "_execute_click_with_download_detection", brief_download_wait)
        object.__setattr__(watchdog, "atlas_download_wait", True)

    def __init__(self, *, cdp_url: str, browser_profile: BrowserProfile) -> None:
        super().__init__(cdp_url=cdp_url, browser_profile=browser_profile)  # pyright: ignore[reportUnknownMemberType] - browser_use's unrelated viewport overloads take untyped dicts
        self._dialogs = Dialogs(self)

    async def start(self) -> None:
        try:
            await super().start()
        except RuntimeError as error:
            if isinstance(error.__cause__, PageStuck):
                raise error.__cause__ from None
            raise

    async def reconnect(self) -> None:
        """Clear failed replacement state and finish cleanup despite repeated cancellation.

        Focused backport of browser-use ccd22fef; reconnect never repeats page actions.
        """
        try:
            await super().reconnect()
        except BaseException:
            await self._clear_connection()
            raise

    async def reconnect_existing(self) -> None:
        """Reattach only the last verified page; never create or choose a substitute tab."""
        async with self._reconnect_lock:
            target = self.agent_focus_target_id or self._previous_page
            if target is None or self.cdp_url is None:
                raise PageStuck(
                    "Chrome's previous page cannot be verified. You still have control."
                )
            intentional = self._intentional_stop
            self._intentional_stop = True
            try:
                await self._clear_connection()
                client = TimeoutWrappedCDPClient(
                    self.cdp_url,
                    additional_headers=self.browser_profile.headers or None,
                    max_ws_frame_size=200 * 1024 * 1024,
                )
                self._cdp_client_root = client
                await client.start()
                targets = (await client.send.Target.getTargets())["targetInfos"]
                if not any(
                    item["targetId"] == target and item["type"] == "page" for item in targets
                ):
                    raise PageStuck("Chrome's previous page is gone. You still have control.")
                self.session_manager = SessionManager(self)
                await self.session_manager.start_monitoring()
                await client.send.Target.setAutoAttach(
                    params={"autoAttach": True, "waitForDebuggerOnStart": False, "flatten": True}
                )
                await self.get_or_create_cdp_session(target, focus=True)
                self._attach_ws_drop_callback()
            except BaseException:
                await self._clear_connection()
                raise
            finally:
                self._intentional_stop = intentional

    async def _clear_connection(self) -> None:
        client, manager = self._cdp_client_root, self.session_manager
        self._cdp_client_root = None
        self.session_manager = None
        self.agent_focus_target_id = None

        async def cleanup() -> None:
            try:
                if client is not None:
                    with contextlib.suppress(Exception):
                        await client.stop()
            finally:
                if manager is not None:
                    with contextlib.suppress(Exception):
                        await manager.clear()

        await finish_cleanup(cleanup())

    async def get_or_create_cdp_session(
        self, target_id: TargetID | None = None, focus: bool = True
    ) -> CDPSession:
        if target_id is not None and self.session_manager is not None:
            try:
                async with asyncio.timeout(_ATTACH_SECONDS):
                    while not await self.session_manager.validate_session(target_id):
                        # Readiness: docs/adr/2026-10-18-wait-for-browser-attachment.md.
                        await self.cdp_client.send.Target.getTargetInfo(
                            params={"targetId": target_id}
                        )
                        await asyncio.sleep(0.05)
            except TimeoutError:
                raise PageStuck(
                    "Chrome did not finish attaching the page within "
                    f"{_ATTACH_SECONDS:g} seconds. Observe it again before acting."
                ) from None
        session = await super().get_or_create_cdp_session(target_id, focus=False)
        manager = self.session_manager
        assert manager is not None
        if focus and manager.get_target(session.target_id).target_type == "page":
            self.agent_focus_target_id = session.target_id
            self._previous_page = session.target_id
        return session

    async def wait_until_closed(self, target_id: TargetID, *, deadline: float) -> None:
        """Confirm target disappearance within the close action's original deadline."""
        try:
            async with asyncio.timeout(max(0, deadline - time.monotonic())):
                while True:
                    targets = await self.cdp_client.send.Target.getTargets()
                    if all(target["targetId"] != target_id for target in targets["targetInfos"]):
                        return
                    await asyncio.sleep(0.05)
        except TimeoutError:
            raise PageStuck(
                "Chrome did not confirm that the tab closed. Observe the tabs again before acting."
            ) from None


def session_for(cdp_url: str, downloads: Path) -> ReadySession:
    """Construct the owned browser driver without extensions, telemetry or page highlights."""
    return ReadySession(
        cdp_url=cdp_url,
        browser_profile=BrowserProfile(
            keep_alive=True,
            enable_default_extensions=False,
            highlight_elements=False,
            downloads_path=downloads,
        ),
    )


async def stop_for_good(*buses: Any) -> None:
    """Stop browser-use's event buses once Chrome is closed. bubus starts a stopped bus again on
    any dispatch, so a Chrome event heard while the session stopped can leave one running, and
    its loop swallows the cancel that ends `asyncio.run`: the service would never shut down.
    SDK shutdown errors propagate to the caller."""
    for bus in buses:
        await bus.stop(clear=True)


async def process_event(session: ReadySession, event: object) -> object:
    """Run SDK handlers attached to this request, preserving cancellation and failed results.

    SDK errors propagate; success=false is a refusal with the SDK's reason preserved.
    """
    bus = cast(Any, session.event_bus)
    dispatched = cast(Any, event)
    # These are top-level actions. Register the same public bookkeeping as dispatch, but
    # keep handlers on this request with step so a deadline cancels and drains them.
    dispatched.event_path.append(bus.name)
    bus.event_history[dispatched.event_id] = dispatched
    try:
        await bus.step(dispatched)
        result = cast(object, await dispatched.event_result(raise_if_any=True, raise_if_none=False))
    except asyncio.CancelledError:
        await bus.cancel_descendants(dispatched)
        raise
    refuse_failed_action(result)
    return result
