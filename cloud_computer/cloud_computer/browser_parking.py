"""Own parked review pages, their expiry and their guarded send/release lifecycle."""

import asyncio
import contextlib
import json
import time
import uuid
from collections.abc import Awaitable, Callable

from browser_use.actor.page import Page as TargetPage
from browser_use.browser.events import CloseTabEvent, SwitchTabEvent
from browser_use.dom.views import (  # pyright: ignore[reportMissingTypeStubs] - browser_use ships no type stubs
    EnhancedDOMTreeNode,
)

from cloud_computer import browser_session_state
from cloud_computer.browser_errors import EXPIRED, ElementGone, RepTookOver
from cloud_computer.browser_images import JPEG_QUALITY
from cloud_computer.browser_parked_send import send_on
from cloud_computer.browser_pixels import AT_POINT
from cloud_computer.browser_session_state import ANSWER_SECONDS as _ANSWER_SECONDS
from cloud_computer.browser_startup import ReadySession as BrowserSession
from cloud_computer.contracts import Parked, ParkedField, SendOutcome
from cloud_computer.credentials import SENSITIVE_ELEMENT, refuse_filled_credentials
from cloud_computer.page_calls import call_on, evaluate
from cloud_computer.parking import (
    MARK_BUTTON,
    MARK_PRESSED,
    PRESSES,
    PUT_TYPED,
    READ_TOTAL,
    RECORD_FIELDS,
    ParkedPage,
    pressed_send,
    recorded_fields,
    typed_key,
)


class ParkedPages:
    def __init__(
        self,
        session: Callable[[], BrowserSession],
        dispatched: Callable[[BrowserSession, object], Awaitable[object]],
        fresh_tab: Callable[[BrowserSession], Awaitable[None]],
        control_epoch: Callable[[], int],
        give_up_after: float,
        parked_for: float,
        element: Callable[[BrowserSession, int], Awaitable[EnhancedDOMTreeNode]],
    ) -> None:
        self._session = session
        self._element = element
        self._dispatched = dispatched
        self._fresh_tab = fresh_tab
        self._control_epoch = control_epoch
        self._give_up_after = give_up_after
        self._parked_for = parked_for
        self._parked: dict[str, ParkedPage] = {}

    @property
    def targets(self) -> set[str]:
        return {page.target_id for page in self._parked.values()}

    def clear(self) -> None:
        self._parked.clear()

    async def park(
        self,
        ref: int | None,
        *,
        at: tuple[int, int] | None = None,
        typed: tuple[int, str] | None = None,
    ) -> Parked:
        """Hold the page in front still with its send button and its fields' words, for the
        user's yes; Atlas carries on in a fresh tab. The button is the element `ref`; else the
        one a click at the viewport point `at` presses; else the one Enter presses in the field
        `typed` names once its words are put in as words (`parking.PUT_TYPED`, the line break
        that ends them dropped), or in the focused field (`parking.MARK_PRESSED`), each the first
        that reads as a send. The browser has moved off held tabs already."""
        session = self._session()
        self.expire()
        node = await self._element(session, ref) if ref is not None else None
        field = await self._element(session, typed[0]) if typed is not None else None
        page = await session.must_get_current_page()
        if field is not None and typed is not None:
            if await call_on(session, field.backend_node_id, SENSITIVE_ELEMENT) == "yes":
                raise RepTookOver("Credential fields require Take over and explicit Hand back.")
            words = typed[1].rstrip("\r\n")
            await call_on(session, field.backend_node_id, PUT_TYPED, words)
        await refuse_filled_credentials(page, give_up_after=self._give_up_after)
        parked_id = uuid.uuid4().hex[:12]
        if node is not None:
            button = await call_on(session, node.backend_node_id, MARK_BUTTON, parked_id)
        elif field is not None and typed is not None:
            button = await self._mark_typed(session, field, typed_key(typed[1]), parked_id)
        else:
            button = await self._mark_pressed(page, at, parked_id)
        fields = recorded_fields(await evaluate(page, RECORD_FIELDS, parked_id))
        total = await evaluate(page, READ_TOTAL)
        picture = await page.screenshot(format="jpeg", quality=JPEG_QUALITY)
        url, title = await page.get_url(), await page.get_title()
        target_id = session.agent_focus_target_id
        assert target_id is not None
        self._parked[parked_id] = ParkedPage(
            parked_id, target_id, url, title, button, fields, time.monotonic(), total
        )
        await self._fresh_tab(session)
        return Parked(
            parked_id=parked_id,
            url=url,
            title=title,
            button=button,
            fields=[
                ParkedField(label=each.label, value=each.value, one_line=each.one_line)
                for each in fields
            ],
            picture=picture,
            total=total,
        )

    async def _mark_pressed(self, page: TargetPage, at: tuple[int, int] | None, id: str) -> str:
        """Mark the control that reads as a send among those a click at `at` presses, or Enter
        on the focused field, as parked page `id`'s button; what it says."""
        point = json.dumps({"x": at[0], "y": at[1]}) if at else ""
        key = "" if at else "enter"
        target = f"(point ? ({AT_POINT})(point) : document.activeElement)"
        presses = await evaluate(
            page, f"(point, key) => ({PRESSES}).call({target}, key)", point, key
        )
        index = _first_send(presses)
        return await evaluate(
            page,
            f"(point, key, index, id) => ({MARK_PRESSED}).call({target}, key, index, id)",
            point,
            key,
            index,
            id,
        )

    async def _mark_typed(
        self, session: BrowserSession, field: EnhancedDOMTreeNode, key: str, id: str
    ) -> str:
        """Mark the control that reads as a send among those `key` presses in `field`."""
        index = _first_send(await call_on(session, field.backend_node_id, PRESSES, key))
        return await call_on(session, field.backend_node_id, MARK_PRESSED, key, index, id)

    async def send(self, parked_id: str, edits: dict[str, str]) -> SendOutcome:
        """Type the rep's edits into the parked page, check every field holds exactly the card's
        words, then click its button and wait for the page to finish loading; nothing is clicked
        unless all match, nor if the user took the cloud computer over meanwhile. A clicked page
        stays open in front of the task's browser."""
        epoch = self._control_epoch()
        self.expire()
        parked = self._parked.pop(parked_id, None)
        if parked is None or parked.target_id not in await browser_session_state.target_ids(
            self._session()
        ):
            return SendOutcome(outcome="expired", detail=EXPIRED)
        session = self._session()
        page = TargetPage(session, parked.target_id)
        outcome = SendOutcome(outcome="expired", detail=EXPIRED)
        # The tab the task works in, which sending brings the parked page in front of.
        working = session.agent_focus_target_id
        try:
            outcome = await send_on(
                parked, page, session, edits, epoch, self._control_epoch, self._give_up_after
            )
            return outcome
        finally:
            if outcome.outcome in ("sent", "unknown"):
                # The page the click led to comes to the front of the task's browser, so the
                # task reads what the site said (sent, or what went wrong) when it carries on.
                with contextlib.suppress(Exception):
                    await self._dispatched(session, SwitchTabEvent(target_id=parked.target_id))
            else:
                if outcome.outcome != "changed":
                    # A changed page stays open, no longer held, for the user to finish on the
                    # Screen.
                    await self._close(parked.target_id)
                # The task's own tab comes back in front: a page behind runs throttled.
                if working is not None and working != parked.target_id:
                    with contextlib.suppress(Exception):
                        await session.cdp_client.send.Target.activateTarget(
                            params={"targetId": working}
                        )

    async def release(self, parked_id: str) -> None:
        """The rep dismissed the card: let go of the parked page."""
        parked = self._parked.pop(parked_id, None)
        if parked is not None:
            await self._close(parked.target_id)

    async def show(self, parked_id: str) -> bool:
        """The rep will send it themselves: stop holding the parked page and bring its tab to the
        front, where they take over and press its button. False when it is gone."""
        parked = self._parked.pop(parked_id, None)
        if parked is None:
            return False
        await self._dispatched(self._session(), SwitchTabEvent(target_id=parked.target_id))
        return True

    def has(self) -> bool:
        """Whether a page is parked, waiting for the rep's yes (for at most two hours)."""
        self.expire()
        return bool(self._parked)

    def expire(self) -> None:
        """Forget expired holds before the caller chooses an automation tab."""
        now = time.monotonic()
        for parked_id, parked in list(self._parked.items()):
            if now - parked.parked_at > self._parked_for:
                del self._parked[parked_id]

    async def _close(self, target_id: str) -> None:
        # A tab whose page hangs still closes; one that won't is left to Chrome.
        with contextlib.suppress(Exception):
            async with asyncio.timeout(_ANSWER_SECONDS * 3):
                await self._dispatched(self._session(), CloseTabEvent(target_id=target_id))


def _first_send(presses: str) -> str:
    """Where, among the controls `PRESSES` found, the first that reads as a send is."""
    pressed = pressed_send(presses)
    if pressed is None:
        raise ElementGone(
            "Nothing there reads as a send any more: read the page again before proposing it."
        )
    return str(pressed[0])
