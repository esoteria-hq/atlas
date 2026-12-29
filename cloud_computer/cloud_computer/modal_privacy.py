"""Audit native dialog calls before Chrome's modal blocks page inspection."""

import asyncio
import contextlib
from collections.abc import AsyncGenerator, Callable
from typing import TYPE_CHECKING

from browser_use.actor.page import Page as TargetPage
from cdp_use import CDPClient
from cdp_use.cdp.debugger.events import PausedEvent

from cloud_computer.async_cleanup import finish_cleanup
from cloud_computer.credentials import refuse_filled_credentials

if TYPE_CHECKING:
    from browser_use import BrowserSession


_PRIMITIVE_ARGUMENTS = """(() => {
 for (let i = 0; i < arguments.length; i++) {
   const value = arguments[i], type = typeof value;
   if (value !== null && type !== 'string' && type !== 'number' && type !== 'boolean'
       && type !== 'undefined' && type !== 'bigint') return false;
 }
 return true;
})()"""

_ARRIVED = """if (document.readyState !== 'loading') done();
else document.addEventListener('DOMContentLoaded', done, {once: true});"""
_ARRIVING_SECONDS = 5.0


class ModalPrivacy:
    def __init__(self, session: "BrowserSession", allowed: Callable[[], bool]) -> None:
        self._session = session
        self._sentinel: CDPClient | None = None
        self._allowed = allowed
        self._target: str | None = None
        self._on: str | None = None
        self._world: int | None = None
        self._loader: str | None = None
        self._awaiting_navigation = False
        self._breakpoints: dict[str, str] = {}
        self._permit: str | None = None
        self._auditing: set[asyncio.Task[None]] = set()
        self._closing = False

    async def start(self) -> None:
        cdp = await self._session.get_or_create_cdp_session(focus=False)
        self._on = cdp.session_id
        self._target = cdp.target_id
        client = self._session.cdp_client
        tree = await client.send.Page.getFrameTree(session_id=self._on)
        self._loader = tree["frameTree"]["frame"].get("loaderId")
        world = await client.send.Page.createIsolatedWorld(
            params={
                "frameId": tree["frameTree"]["frame"]["id"],
                "worldName": "atlas-dialog-outcome",
            },
            session_id=self._on,
        )
        self._world = world["executionContextId"]
        client.register.Debugger.paused(
            lambda event, session_id=None: self._paused(_breakpoints_hit(event), session_id)
        )
        await client.send.Debugger.enable(session_id=self._on)
        async for kind, identity in self._native_functions(client, self._on):
            point = await client.send.Debugger.setBreakpointOnFunctionCall(
                params={"objectId": identity, "condition": _PRIMITIVE_ARGUMENTS},
                session_id=self._on,
            )
            self._breakpoints[point["breakpointId"]] = kind
        await self._observe_every_call()

    async def _observe_every_call(self) -> None:
        """Chrome permits one function breakpoint per debugger session."""
        assert self._session.cdp_url is not None and self._target is not None
        self._sentinel = CDPClient(self._session.cdp_url)
        await self._sentinel.start()
        attached = await self._sentinel.send.Target.attachToTarget(
            params={"targetId": self._target, "flatten": True}
        )
        source = attached["sessionId"]
        await self._sentinel.send.Debugger.enable(session_id=source)
        async for _, identity in self._native_functions(self._sentinel, source):
            await self._sentinel.send.Debugger.setBreakpointOnFunctionCall(
                params={"objectId": identity}, session_id=source
            )

    async def _native_functions(
        self, client: CDPClient, source: str
    ) -> AsyncGenerator[tuple[str, str]]:
        for kind in ("alert", "confirm", "prompt"):
            function = await client.send.Runtime.evaluate(
                params={"expression": f"window.{kind}", "objectGroup": "atlas-modal-privacy"},
                session_id=source,
            )
            remote = function["result"]
            # Inspector's description cannot be changed by a page's toString.
            if remote.get("description") != f"function {kind}() {{ [native code] }}":
                continue
            identity = remote.get("objectId")
            if identity is not None:
                yield kind, identity

    def consume(self, kind: str) -> bool:
        permit, self._permit = self._permit, None
        return permit == kind and self._allowed()

    def _paused(self, hit: list[str], session_id: str | None) -> None:
        if session_id != self._on or self._closing:
            return
        kinds = {self._breakpoints[point] for point in hit if point in self._breakpoints}
        kind = next(iter(kinds)) if len(kinds) == 1 else None
        auditing = asyncio.create_task(self._audit(kind))
        self._auditing.add(auditing)
        auditing.add_done_callback(self._auditing.discard)

    async def _audit(self, kind: str | None) -> None:
        self._permit = None
        try:
            if kind is not None and self._allowed():
                assert self._target is not None
                await refuse_filled_credentials(
                    TargetPage(self._session, self._target), give_up_after=1
                )
                if self._allowed():
                    self._permit = kind
        except Exception:  # noqa: BLE001 - failed audit withholds all dialog text
            self._permit = None
        finally:
            with contextlib.suppress(Exception):
                async with asyncio.timeout(0.5):
                    await self._session.cdp_client.send.Debugger.resume(session_id=self._on)

    def expect_navigation(self) -> None:
        """Retain replacement readiness even if a following modal interrupts the barrier."""
        self._awaiting_navigation = True

    async def ready(self) -> None:
        """Wait for resumed script, or the replacement document after accepted before-unload.

        The enclosing dialog response owns the deadline; this barrier never retries input.
        """
        await self._replacement_world()
        # A page's own scripts, and so its next dialog, can wait for the rest of it to arrive.
        with contextlib.suppress(TimeoutError, RuntimeError):
            async with asyncio.timeout(_ARRIVING_SECONDS):
                await self._in_world(_ARRIVED)
        await self._replacement_world()
        await self._in_world("setTimeout(done, 0)")

    async def _in_world(self, waiting: str) -> None:
        """Run `waiting` in the page's isolated world until it calls `done`."""
        assert self._world is not None
        await self._session.cdp_client.send.Runtime.evaluate(
            params={
                "expression": f"new Promise(done => {{{waiting}}})",
                "contextId": self._world,
                "returnByValue": True,
                "awaitPromise": True,
            },
            session_id=self._on,
        )

    async def _replacement_world(self) -> None:
        client = self._session.cdp_client
        while self._allowed():
            tree = await client.send.Page.getFrameTree(session_id=self._on)
            frame = tree["frameTree"]["frame"]
            changed = frame.get("loaderId") != self._loader
            if not changed and not self._awaiting_navigation:
                return
            if changed:
                world = await client.send.Page.createIsolatedWorld(
                    params={"frameId": frame["id"], "worldName": "atlas-dialog-outcome"},
                    session_id=self._on,
                )
                self._world = world["executionContextId"]
                self._loader = frame.get("loaderId")
                self._awaiting_navigation = False
                return
            await asyncio.sleep(0.025)
        raise RuntimeError("The dialog's navigation authority expired.")

    async def close(self) -> None:
        async def cleanup() -> None:
            self._closing = True
            self._permit = None
            if self._auditing:
                await asyncio.gather(*tuple(self._auditing), return_exceptions=True)
            if self._on is not None:
                with contextlib.suppress(Exception):
                    async with asyncio.timeout(0.5):
                        await self._session.cdp_client.send.Debugger.disable(session_id=self._on)
                        await self._session.cdp_client.send.Runtime.releaseObjectGroup(
                            params={"objectGroup": "atlas-modal-privacy"}, session_id=self._on
                        )
            if self._sentinel is not None:
                await self._sentinel.stop()
                self._sentinel = None
            self._on = None
            self._world = None

        await finish_cleanup(cleanup())


def _breakpoints_hit(event: PausedEvent) -> list[str]:
    """All the audit reads of a pause: never its call frames, arguments, stacks or script source."""
    return list(event.get("hitBreakpoints", []))
