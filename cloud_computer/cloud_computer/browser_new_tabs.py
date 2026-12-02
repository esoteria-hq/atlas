"""Relate newly opened Chrome targets to one checked action without choosing unrelated popups."""

import asyncio
import json
import re
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Protocol
from urllib.parse import urljoin

from browser_use.browser.events import SwitchTabEvent
from cdp_use import CDPClient
from cdp_use.cdp.page.events import WindowOpenEvent
from cdp_use.cdp.target.types import TargetInfo

from cloud_computer.browser_session_state import open_tabs
from cloud_computer.browser_settle import settled
from cloud_computer.browser_startup import ReadySession, finish_cleanup
from cloud_computer.contracts import Tab
from cloud_computer.page_calls import call_on


class LinkTarget(Protocol):
    @property
    def backend_node_id(self) -> int: ...


@dataclass
class ActionTabs:
    before: set[str]
    opener: str | None
    expected: str | None
    validate: Callable[[], None]
    openings: list[str] = field(default_factory=list[str])

    @classmethod
    async def capture(
        cls, session: ReadySession, node: LinkTarget, validate: Callable[[], None]
    ) -> "ActionTabs":
        targets = await session.cdp_client.send.Target.getTargets()
        raw = await call_on(
            session,
            node.backend_node_id,
            """function() {
 const link = this.closest('a[href]'), opener = this.closest('[onclick]');
 return JSON.stringify({href: link?.href || '', base: this.ownerDocument.baseURI,
   onclick: opener?.getAttribute('onclick') || ''});
}""",
        )
        action = json.loads(raw)
        destination, href = action["base"], action["href"]
        if not href:
            literals = re.findall(
                r"window\.open\(\s*(['\"])([^'\"\\]*)\1\s*(?=[,)])",
                action["onclick"],
            )
            urls = {url for _, url in literals}
            href = next(iter(urls)) if len(urls) == 1 else None
        return cls(
            {info["targetId"] for info in targets["targetInfos"]},
            session.agent_focus_target_id,
            urljoin(destination, href) if href else None,
            validate,
        )

    async def follow(
        self,
        session: ReadySession,
        parked: set[str],
        dispatch: Callable[[ReadySession, object], Awaitable[object]],
    ) -> tuple[list[Tab], str | None]:
        """Follow one related target, preferring the checked link when several opened.

        It looks once the opener has settled after the input (`browser_settle`), by when
        whatever the input opened has opened, or as soon as the input opened a tab: Chrome puts
        the opener behind it then, where it may run too slowly to look at. Readiness shares the
        caller's action deadline.
        Multiple unresolved candidates remain on the original working page for inspection;
        input is never repeated.
        """
        self.validate()
        await settled(until=lambda: bool(self.openings))
        self.validate()
        candidates = await self._candidates(session)
        self.validate()
        if not candidates:
            return [], None
        matching = [info for info in candidates if self.expected and info["url"] == self.expected]
        selected = matching[0] if len(matching) == 1 else None
        if selected is None and self.expected and len(candidates) == len(self.openings) == 1:
            url = self.openings[0]
            if self.expected == url:
                selected = candidates[0]
        if selected and selected["targetId"] not in parked:
            await dispatch(session, SwitchTabEvent(target_id=selected["targetId"]))
            note = "Followed the new tab related to this action; verify its page before input."
        else:
            note = (
                "New tabs do not identify one checked destination; "
                "inspect their URLs/pages before choosing one."
            )
        identities = {info["targetId"] for info in candidates}
        tabs = [
            Tab(
                tab=number,
                url=info["url"][:2048],
                title=info["title"][:500],
                current=target == session.agent_focus_target_id,
            )
            for number, (target, info) in enumerate(await open_tabs(session), 1)
            if target in identities and target not in parked
        ]
        if len(tabs) > 10:
            note += " Only the first ten are shown; list tabs for the rest."
        return tabs[:10], note

    async def _candidates(self, session: ReadySession) -> list[TargetInfo]:
        deadline = asyncio.get_running_loop().time() + 0.4
        while True:
            self.validate()
            targets = await session.cdp_client.send.Target.getTargets()
            candidates = [
                info
                for info in targets["targetInfos"]
                if info["type"] == "page"
                and info["targetId"] not in self.before
                and info.get("openerId") == self.opener
            ]
            for info in candidates:
                cdp = await session.get_or_create_cdp_session(info["targetId"], focus=False)
                self.validate()
                await cdp.cdp_client.send.Runtime.runIfWaitingForDebugger(session_id=cdp.session_id)
            if not candidates and not self.openings:
                return candidates
            ready = candidates and all(
                info["url"] not in ("", "about:blank") for info in candidates
            )
            if (ready and self.openings) or asyncio.get_running_loop().time() >= deadline:
                return candidates
            await asyncio.sleep(0.025)


@asynccontextmanager
async def observe_tabs(
    session: ReadySession, node: LinkTarget, validate: Callable[[], None]
) -> AsyncGenerator[ActionTabs]:
    """Observe source-window openings on a separate connection, preserving SDK handlers."""
    opened = await ActionTabs.capture(session, node, validate)
    validate()
    assert session.cdp_url is not None and opened.opener is not None
    client = CDPClient(session.cdp_url)
    try:
        await client.start()
        attached = await client.send.Target.attachToTarget(
            params={"targetId": opened.opener, "flatten": True}
        )
        source = attached["sessionId"]

        def window_open(info: WindowOpenEvent, session_id: str | None = None) -> None:
            if session_id == source and len(opened.openings) < 20:
                opened.openings.append(info["url"][:2048])

        client.register.Page.windowOpen(window_open)
        await client.send.Page.enable(session_id=source)
        validate()
        yield opened
    finally:
        await finish_cleanup(client.stop())
