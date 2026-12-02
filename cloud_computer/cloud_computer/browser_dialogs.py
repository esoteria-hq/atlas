"""Task-owned JavaScript dialog observations; confirmations require checked, one-use scope."""

import asyncio
import hashlib
import json
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from browser_use.browser.events import TabCreatedEvent
from browser_use.browser.watchdog_base import BaseWatchdog
from cdp_use.cdp.page.events import JavascriptDialogClosedEvent, JavascriptDialogOpeningEvent

from cloud_computer.async_cleanup import finish_cleanup
from cloud_computer.browser_errors import ElementGone, NotAllowed, PageStuck
from cloud_computer.contracts import DialogOutcome, Page
from cloud_computer.modal_privacy import ModalPrivacy

if TYPE_CHECKING:
    from browser_use import BrowserSession


@dataclass(frozen=True)
class DialogSource:
    page: Page
    target: str
    epoch: int
    deadline: float


@dataclass
class Pending:
    outcome: DialogOutcome
    session_id: str
    source: DialogSource


class Dialogs:
    def __init__(self, session: "BrowserSession") -> None:
        self._session = session
        self._epoch: Callable[[], int] = lambda: 0
        self._targets: dict[str, str] = {}
        self._proof: DialogSource | None = None
        self._pending: Pending | None = None
        self._opened = asyncio.Event()
        self._feedback: DialogOutcome | None = None
        self._privacy: ModalPrivacy | None = None
        self._closed_count: dict[str | None, int] = {}

    def bind(self, epoch: Callable[[], int]) -> None:
        self._epoch = epoch

    def attach(self) -> None:
        """Replace only this session's pinned SDK popup handler before initial tab events."""
        watchdog = self._session._popups_watchdog  # pyright: ignore[reportPrivateUsage] - browser_use keeps its popup watchdog private, and its handler is replaced here
        BaseWatchdog.detach_handler_from_session(  # pyright: ignore[reportUnknownMemberType] - browser_use leaves the handler's type unknown
            self._session, TabCreatedEvent, watchdog.on_TabCreatedEvent
        )
        self._session.event_bus.on(TabCreatedEvent, self.on_TabCreatedEvent)

    async def on_TabCreatedEvent(self, event: TabCreatedEvent) -> None:
        cdp = await self._session.get_or_create_cdp_session(event.target_id, focus=False)
        self._targets[cdp.session_id] = event.target_id
        self._session.cdp_client.register.Page.javascriptDialogOpening(self._opening)
        self._session.cdp_client.register.Page.javascriptDialogClosed(self._closed)
        await cdp.cdp_client.send.Page.enable(session_id=cdp.session_id)

    def _opening(self, event: JavascriptDialogOpeningEvent, session_id: str | None = None) -> None:
        # No raw message logging or SDK popup history. Unverified/background messages stay private.
        proof = self._proof
        if session_id is None or self._pending is not None or proof is None:
            return
        if self._targets.get(session_id) != proof.target or proof.epoch != self._epoch():
            return
        if time.monotonic() >= proof.deadline:
            return
        kind = event["type"]
        message = "Dialog text withheld: private field state could not be checked."
        if kind == "beforeunload":
            message = "Leaving this page may discard unsaved changes."
        elif self._privacy is not None and self._privacy.consume(kind):
            message = event["message"][:1000]
        outcome = DialogOutcome(id=uuid.uuid4().hex, kind=kind, message=message, state="pending")
        self._pending = Pending(outcome, session_id, proof)
        self._opened.set()

    def _closed(self, event: JavascriptDialogClosedEvent, session_id: str | None = None) -> None:
        # Never read userInput or attribute a human response to Atlas.
        self._closed_count[session_id] = self._closed_count.get(session_id, 0) + 1
        if self._pending is not None and self._pending.session_id == session_id:
            self._pending = None
            self._proof = None
            self._feedback = None

    def observation(self) -> Page | None:
        pending = self._pending
        if pending is None:
            return None
        uncertain = pending.outcome.state == "unknown"
        if not uncertain:
            self._validate(pending.outcome.id)
        return pending.source.page.model_copy(
            update={
                "dialog": pending.outcome,
                "snapshot": "",
                "notice": (
                    "The dialog response is uncertain and cannot be repeated. "
                    "The page is still blocked; use Take over to inspect it, then Hand back."
                    if uncertain
                    else "Website dialog pending. The page cannot be read until it is resolved. "
                    "Check its effect against the request; never repeat the triggering action."
                ),
            }
        )

    async def run(
        self, action: Callable[[], Awaitable[None]], page: Page, deadline: float
    ) -> Page | None:
        """Race one action against its modal using the original deadline and authority.

        A modal cancels and drains the action without replay, returning a blocked observation
        until checked scope resolves it. Cancellation drains every child and privacy adapter.
        """
        target = self._session.agent_focus_target_id
        assert target is not None
        self._proof = DialogSource(page, target, self._epoch(), deadline)
        self._feedback = None
        self._opened.clear()
        await self._close_privacy()
        epoch = self._epoch()
        self._privacy = ModalPrivacy(
            self._session,
            lambda: (
                self._epoch() == epoch
                and time.monotonic() < deadline
                and self._session.agent_focus_target_id == target
            ),
        )
        working: asyncio.Future[None] | None = None
        opened: asyncio.Task[bool] | None = None
        try:
            await self._privacy.start()
            working = asyncio.ensure_future(action())
            opened = asyncio.create_task(self._opened.wait())
            await asyncio.wait((working, opened), return_when=asyncio.FIRST_COMPLETED)
            if self._pending is not None:
                working.cancel()
                await finish_cleanup(self._join(working))
                return await self._automatic()
            await working
            return None
        finally:
            caller = asyncio.current_task()

            async def cleanup() -> None:
                if working is not None:
                    working.cancel()
                if opened is not None:
                    opened.cancel()
                await self._join(*[t for t in (working, opened) if t is not None])
                if self._pending is None or caller is not None and caller.cancelling():
                    self._proof = None
                    await self._close_privacy()

            await finish_cleanup(cleanup())

    async def _automatic(self) -> Page | None:
        for _ in range(5):
            pending = self._pending
            if pending is None:
                return None
            if pending.outcome.kind not in ("alert", "prompt"):
                return self.observation()
            evidence = await self.evidence(pending.outcome.id)
            await self._respond(
                pending.outcome.id, pending.outcome.kind == "alert", str(evidence["digest"])
            )
        return self.observation()

    async def _join(self, *tasks: Awaitable[object]) -> None:
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _close_privacy(self) -> None:
        privacy, self._privacy = self._privacy, None
        if privacy is not None:
            await privacy.close()

    async def suspend(self) -> None:
        """Stop modal inspection before private control; never respond to a pending choice."""
        self._proof = None
        await self._close_privacy()

    def feedback(self, page: Page) -> Page:
        return page.model_copy(update={"dialog": self._feedback}) if self._feedback else page

    def _validate(self, identity: str) -> Pending:
        pending = self._pending
        if pending is None or pending.outcome.id != identity:
            raise ElementGone("That dialog no longer has a pending one-use observation.")
        if pending.outcome.state != "pending":
            raise ElementGone("The dialog response is uncertain and cannot be repeated.")
        if pending.source.epoch != self._epoch() or time.monotonic() >= pending.source.deadline:
            raise ElementGone("Dialog authority expired or changed; inspect the computer again.")
        if pending.source.target != self._session.agent_focus_target_id:
            raise ElementGone("The dialog's original tab is no longer selected.")
        return pending

    async def evidence(self, identity: str) -> dict[str, object]:
        pending = self._validate(identity)
        try:
            async with asyncio.timeout(max(0, pending.source.deadline - time.monotonic())):
                await self._session.cdp_client.send.Target.getTargetInfo(
                    params={"targetId": pending.source.target}
                )
        except (TimeoutError, RuntimeError, ConnectionError):
            raise ElementGone("Chrome did not confirm this pending dialog's tab.") from None
        self._validate(identity)
        context = {
            "url": pending.source.page.url,
            "title": pending.source.page.title,
            "operation": "resolve_website_dialog",
            "dialog": pending.outcome.model_dump(),
        }
        return {
            "context": context,
            "digest": hashlib.sha256(json.dumps(context).encode()).hexdigest(),
        }

    async def handle(self, identity: str, accept: bool, expected: str | None) -> Page | None:
        await self._respond(identity, accept, expected)
        return await self._automatic()

    async def _respond(self, identity: str, accept: bool, expected: str | None) -> None:
        evidence = await self.evidence(identity)
        if not expected or evidence["digest"] != expected:
            raise NotAllowed("Check this exact dialog's requested scope before responding.")
        pending = self._validate(identity)
        if accept and pending.outcome.kind == "prompt":
            raise NotAllowed("Prompt submission is unsupported; cancel it or use Take over.")
        if accept and pending.outcome.kind == "beforeunload" and self._privacy is not None:
            self._privacy.expect_navigation()
        self._pending = None
        self._opened.clear()
        closed = self._closed_count.get(pending.session_id, 0)
        try:
            async with asyncio.timeout(max(0, pending.source.deadline - time.monotonic())):
                await self._session.cdp_client.send.Page.handleJavaScriptDialog(
                    params={"accept": accept}, session_id=pending.session_id
                )
                ready = asyncio.create_task(self._ready())
                opened = asyncio.create_task(self._opened.wait())
                try:
                    async with asyncio.timeout(max(0, pending.source.deadline - time.monotonic())):
                        await asyncio.wait((ready, opened), return_when=asyncio.FIRST_COMPLETED)
                        if self._pending is None:
                            await ready
                finally:
                    ready.cancel()
                    opened.cancel()
                    await finish_cleanup(self._join(ready, opened))
        except (TimeoutError, RuntimeError, ConnectionError, asyncio.CancelledError) as error:
            pending.outcome = pending.outcome.model_copy(update={"state": "unknown"})
            self._feedback = pending.outcome
            if self._pending is None and self._closed_count.get(pending.session_id, 0) == closed:
                self._pending = pending
            self._proof = None
            await self._close_privacy()
            if isinstance(error, asyncio.CancelledError):
                raise
            raise PageStuck(
                "The dialog outcome is uncertain. Inspect before further input."
            ) from None
        self._feedback = pending.outcome.model_copy(
            update={"state": "accepted" if accept else "cancelled"}
        )
        if self._pending is None:
            self._proof = None
            await self._close_privacy()

    async def _ready(self) -> None:
        if self._privacy is None:
            raise ElementGone("The dialog's observation no longer has a live privacy guard.")
        await self._privacy.ready()
