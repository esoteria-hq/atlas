"""Private values into the task's page: a private fill (`private_fill.fill`), its preflight
(`private_fill.preflight`) and paying at a recorded checkout with a one-time card
(`checkout.pay`), all typed by the service itself."""

from collections.abc import Awaitable, Callable

from browser_use.browser.events import ClickElementEvent
from browser_use.dom.views import (  # pyright: ignore[reportMissingTypeStubs] - browser_use ships no type stubs
    EnhancedDOMTreeNode,
)

from cloud_computer import checkout, private_fill
from cloud_computer.browser_errors import BrowserRefusal, RepTookOver
from cloud_computer.browser_images import JPEG_QUALITY
from cloud_computer.browser_interactions import glide_onto
from cloud_computer.browser_startup import ReadySession
from cloud_computer.contracts import (
    CheckoutCard,
    CheckoutOutcome,
    Page,
    PrivateFillReceipt,
    PrivateFillRequest,
    PrivatePreflight,
    PrivatePreflightRequest,
)
from cloud_computer.credentials import within
from cloud_computer.page_calls import call_on

type Session = Callable[[], ReadySession]
type OnSession = Callable[[ReadySession], Awaitable[None]]


class PrivateInput:
    def __init__(
        self,
        started: Session,
        off_parked_tabs: OnSession,
        validate_evidence: Callable[[int, str | None], Awaitable[None]],
        element: Callable[[ReadySession, int], Awaitable[EnhancedDOMTreeNode]],
        dispatched: Callable[[ReadySession, object], Awaitable[object]],
        read: Callable[[ReadySession], Awaitable[Page]],
        check_capture: Callable[[], Awaitable[None]],
        give_up_after: float,
    ) -> None:
        self._started, self._off_parked_tabs = started, off_parked_tabs
        self._validate_evidence, self._element = validate_evidence, element
        self._dispatched, self._read = dispatched, read
        self._check_capture = check_capture
        self._give_up_after = give_up_after

    async def fill(self, asked: PrivateFillRequest) -> PrivateFillReceipt:
        """Type `asked`'s values into the page in front (`private_fill.fill`); only a receipt
        comes back, never the page."""
        session = self._started()
        await self._off_parked_tabs(session)
        page = await session.must_get_current_page()

        async with within(self._give_up_after):
            return await private_fill.fill(
                asked,
                chrome=private_fill.UnloggedPage(
                    session.cdp_client.send, await page.session_id, site=asked.origin
                ),
                url=await page.get_url(),
                target_id=page._target_id,  # pyright: ignore[reportPrivateUsage] - browser_use's page keeps its target id private
                held=session.held_fills,
                mark_element=self._marker(session, asked.origin),
            )

    async def preflight(self, asked: PrivatePreflightRequest) -> PrivatePreflight:
        """Whether each of `asked`'s targets can be filled on the page in front
        (`private_fill.preflight`); nothing is typed."""
        session = self._started()
        await self._off_parked_tabs(session)
        page = await session.must_get_current_page()

        async with within(self._give_up_after):
            return await private_fill.preflight(
                asked,
                chrome=private_fill.UnloggedPage(
                    session.cdp_client.send, await page.session_id, site=asked.origin
                ),
                url=await page.get_url(),
                mark_element=self._marker(session, asked.origin),
            )

    def _marker(self, session: ReadySession, site: str) -> private_fill.MarkField:
        """Marks a snapshot's numbered element on `session`'s page as `MARK_ELEMENT` does, while
        the page is on `site`."""

        async def mark_element(ref: int, key: str, kind: str) -> str:
            node = await self._element(session, ref)
            return await call_on(
                session, node.backend_node_id, private_fill.MARK_ELEMENT, key, kind, site
            )

        return mark_element

    async def fill_and_pay(
        self, ref: int, expected: str | None, card: CheckoutCard
    ) -> CheckoutOutcome:
        """Pay with `card` at the checkout whose pay button is `ref` (`checkout.pay`), answering
        the page afterwards; take over, nothing typed, unless it still matches `expected`."""
        session = self._started()
        await self._off_parked_tabs(session)
        if not expected:
            return CheckoutOutcome(outcome="take_over", detail=checkout.CHANGED)
        try:
            await self._validate_evidence(ref, expected)
            button = await self._element(session, ref)
        except RepTookOver:
            return CheckoutOutcome(outcome="take_over", detail=checkout.UNCHECKED)
        except BrowserRefusal:
            return CheckoutOutcome(outcome="take_over", detail=checkout.CHANGED)
        page = await session.must_get_current_page()

        async def click() -> None:
            await self._dispatched(session, ClickElementEvent(node=button))

        async def approach() -> None:
            await glide_onto(session, button)

        site = private_fill.page_origin(await page.get_url())
        if not site:
            # With no site to hold it to, the card would be typed unchecked.
            return CheckoutOutcome(outcome="take_over", detail=checkout.UNCHECKED)
        paid = await checkout.pay(
            card,
            chrome=private_fill.UnloggedPage(
                session.cdp_client.send, await page.session_id, site=site
            ),
            hushed=session.held_fills.typing(page._target_id),  # pyright: ignore[reportPrivateUsage] - browser_use's page keeps its target id private
            click=click,
            give_up_after=self._give_up_after,
            approach=approach,
        )
        if paid.outcome == "take_over":
            return paid
        try:
            async with within(self._give_up_after):
                shown = await self._read(session)
        except Exception:  # noqa: BLE001 - the outcome stands without a picture of it
            return paid
        jpeg: str | None = None
        try:
            async with within(self._give_up_after):
                # The read hides what the private fill typed; a picture would show it plainly.
                await self._check_capture()
                jpeg = await page.screenshot(format="jpeg", quality=JPEG_QUALITY)
        except Exception:  # noqa: BLE001 - the page afterwards stands without a picture of it
            jpeg = None
        return checkout.shown(paid, shown, jpeg, card)
