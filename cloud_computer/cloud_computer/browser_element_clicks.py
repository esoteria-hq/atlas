"""Guarded element pointer input, verified edits, tab following and download outcomes."""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

from browser_use.browser.events import ClickElementEvent
from browser_use.dom.views import (  # pyright: ignore[reportMissingTypeStubs] - browser_use ships no type stubs
    EnhancedDOMTreeNode,
)

from cloud_computer.browser_downloads import Transfers, click_result
from cloud_computer.browser_errors import TOOK_OVER, NotAllowed, RepTookOver
from cloud_computer.browser_forms import CheckedEdit, Edit
from cloud_computer.browser_interactions import COVERED, glide_onto
from cloud_computer.browser_interactions import pointer as _pointer
from cloud_computer.browser_new_tabs import observe_tabs
from cloud_computer.browser_pixels import Pixels
from cloud_computer.browser_startup import ReadySession as BrowserSession
from cloud_computer.challenges import Attempt
from cloud_computer.contracts import DownloadOutcome, Page, Tab
from cloud_computer.page_calls import call_on
from cloud_computer.parking import PRESSES, refuse_send


class RunAction(Protocol):
    def __call__(
        self,
        action: Callable[[BrowserSession], Awaitable[None]],
        *,
        edits: Sequence[Edit] = (),
        attempt: Attempt = None,
    ) -> Awaitable[Page]: ...


@dataclass(frozen=True)
class ElementClicks:
    session: Callable[[], BrowserSession]
    resolve: Callable[[BrowserSession, int], Awaitable[EnhancedDOMTreeNode]]
    check_evidence: Callable[[int, str | None], Awaitable[None]]
    dispatch: Callable[[BrowserSession, object], Awaitable[object]]
    run_action: RunAction
    transfers: Transfers
    pixels: Pixels
    parked: Callable[[], set[str]]
    control_epoch: Callable[[], int]

    async def run(
        self,
        ref: int,
        expected: str | None = None,
        *,
        mode: str = "click",
        modifiers: Sequence[str] = (),
        checked: bool | None = None,
        hold_ms: int | None = None,
    ) -> Page:
        edits: list[Edit] = []
        before = {row.id for row in self.transfers.status().downloads if row.state == "completed"}
        downloads: list[DownloadOutcome] = []
        new_tabs: list[Tab] = []
        tab_notice: str | None = None
        epoch = self.control_epoch()

        def validate() -> None:
            if self.control_epoch() != epoch:
                raise RepTookOver(TOOK_OVER)

        async def check() -> None:
            await self.check_evidence(ref, expected)
            if mode != "hover":
                node = await self.resolve(self.session(), ref)
                refuse_send(
                    await call_on(self.session(), node.backend_node_id, PRESSES, ""), "Clicking"
                )
            validate()

        async def click(session: BrowserSession) -> None:
            nonlocal tab_notice
            await check()
            node = await self.resolve(session, ref)
            if checked is not None:
                if mode != "click" or modifiers:
                    raise NotAllowed("Desired checked state requires an ordinary unmodified click.")
                edited = CheckedEdit(node, checked)
                edits.append(edited)
                if not await edited.needs_change(session):
                    return
                await check()
            async with observe_tabs(session, node, validate) as opened:
                if mode != "click" or modifiers:
                    self.pixels.clear()
                    await _pointer(
                        session,
                        node,
                        mode=mode,
                        modifiers=modifiers,
                        check=check,
                        hold=(hold_ms or 0) / 1000,
                        still=validate,
                    )
                    if mode == "hover":
                        return
                else:
                    # Never a script's click on a target the glide left covered (browser-use's
                    # fallback), nor a press on what covers it.
                    if await glide_onto(session, node) == "lost":
                        raise NotAllowed(COVERED)
                    await check()
                    downloads.extend(
                        await click_result(
                            session,
                            ClickElementEvent(node=node),
                            self.dispatch,
                            self.transfers,
                        )
                    )
                related, tab_notice = await opened.follow(session, self.parked(), self.dispatch)
                new_tabs.extend(related)

        page = await self.run_action(
            click, edits=edits, attempt="pointer" if mode != "hover" else None
        )
        downloads = self.transfers.completed_after(before, downloads)
        return page.model_copy(
            update={"download_updates": downloads, "new_tabs": new_tabs, "tab_notice": tab_notice}
        )
