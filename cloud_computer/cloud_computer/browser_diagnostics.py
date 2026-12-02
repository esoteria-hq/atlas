"""A separately owned, bounded, value-free console/network failure observer for one live tab, and
that tab's requests in flight, which an action's settling waits out (`browser_settle`)."""

import asyncio
import contextlib
import time
import uuid
from collections.abc import Callable

from cdp_use import CDPClient
from cdp_use.cdp.network.events import (
    LoadingFailedEvent,
    LoadingFinishedEvent,
    RequestWillBeSentEvent,
    ResponseReceivedEvent,
)
from cdp_use.cdp.runtime.events import ConsoleAPICalledEvent, ExceptionThrownEvent

from cloud_computer.async_cleanup import finish_cleanup
from cloud_computer.browser_settle import FRESH_REQUEST, Traffic
from cloud_computer.browser_startup import ReadySession
from cloud_computer.contracts import BrowserDiagnostics, DiagnosticEntry

_LIMITATION = (
    "Current-tab failures observed since attachment only; no earlier history or worker coverage. "
    "Observation disconnects on a protocol message over 64 KiB; normal browsing continues. "
    "At most 200 events/50 groups; omissions are counted. URLs, request IDs, headers, bodies, "
    "console arguments/messages and stack traces are never retained or returned. HTTP failures "
    "and page exceptions describe the website, not proof of a driver failure or business outcome."
)
_RESOURCES = {
    "Document",
    "Stylesheet",
    "Image",
    "Media",
    "Font",
    "Script",
    "TextTrack",
    "XHR",
    "Fetch",
    "Prefetch",
    "EventSource",
    "WebSocket",
    "Manifest",
    "SignedExchange",
    "Ping",
    "CSPViolationReport",
    "Preflight",
    "Other",
}
# Requests that never hold an action's settling: streams and pings stay open or go unanswered,
# and pictures, fonts and prefetches change how a page looks, never what it says.
_UNHELD = {
    "WebSocket",
    "EventSource",
    "Media",
    "Ping",
    "Manifest",
    "Image",
    "Font",
    "TextTrack",
    "Prefetch",
    "CSPViolationReport",
}
_CLASSES = {
    "Error",
    "TypeError",
    "RangeError",
    "ReferenceError",
    "SyntaxError",
    "URIError",
    "EvalError",
}


class _Requests:
    """The tab's requests in flight by id (when each started, and whether it is for a new top
    document), and when one last started or ended. Ids and times only, never a URL."""

    def __init__(self) -> None:
        self._open: dict[str, tuple[float, bool]] = {}
        self._last = 0.0

    def clear(self) -> None:
        self._open.clear()
        self._last = 0.0

    def started(self, request: str, *, document: bool) -> None:
        now = time.monotonic()
        if len(self._open) >= 500:
            self._open = {key: row for key, row in self._open.items() if now - row[0] < 30}
        if len(self._open) < 500:
            self._open[request] = (now, document)
        self._last = now

    def ended(self, request: str) -> None:
        if self._open.pop(request, None) is not None:
            self._last = time.monotonic()

    def traffic(self) -> Traffic:
        now = time.monotonic()
        return Traffic(
            fresh=sum(now - started < FRESH_REQUEST for started, _ in self._open.values()),
            quiet_for=now - self._last,
            opening=any(document for _, document in self._open.values()),
        )


class Diagnostics:
    def __init__(
        self,
        started: Callable[[], ReadySession],
        epoch: Callable[[], int],
        allowed: Callable[[], bool],
    ) -> None:
        self._started = started
        self._epoch, self._allowed = epoch, allowed
        self._client: CDPClient | None = None
        self._watch: asyncio.Task[None] | None = None
        self._authority: int | None = None
        self._binding: tuple[int, str | None] | None = None
        self._session: ReadySession | None = None
        self._source = ""
        self._rows: dict[tuple[str, str, int | None, str, str], DiagnosticEntry] = {}
        self._events, self._omitted = 0, 0
        self._requests = _Requests()

    def clear(self) -> None:
        """Fence synchronous callbacks immediately; asynchronous close drains the owned socket."""
        self._authority = None
        self._requests.clear()
        self._rows.clear()
        self._events, self._omitted = 0, 0
        self._source = ""

    def _owned(self) -> bool:
        return (
            self._authority == self._epoch()
            and self._allowed()
            and self._session is not None
            and self._session.is_cdp_connected
            and self._binding == (id(self._session.cdp_client), self._session.agent_focus_target_id)
        )

    async def bind(self, session: ReadySession) -> None:
        """Best-effort separate attachment; observation failure never breaks ordinary browsing."""
        if not session.is_cdp_connected:
            await self.close()
            return
        binding = (id(session.cdp_client), session.agent_focus_target_id)
        if (
            self._client is not None
            and self._listening(self._client)
            and self._binding == binding
            and self._owned()
        ):
            return
        await self.close()
        if not self._allowed() or session.agent_focus_target_id is None or not session.cdp_url:
            return
        self._authority, self._binding, self._session = self._epoch(), binding, session
        client = CDPClient(session.cdp_url, max_ws_frame_size=64 * 1024)
        try:
            async with asyncio.timeout(1):
                await client.start()
                attached = await client.send.Target.attachToTarget(
                    params={"targetId": session.agent_focus_target_id, "flatten": True}
                )
                source = attached["sessionId"]
                self._register(client, source)
                await client.send.Network.enable(session_id=source)
                await client.send.Runtime.enable(session_id=source)
                # Runtime.enable may replay buffered pre-attachment console events.
                self._rows.clear()
                self._events, self._omitted = 0, 0
                if not self._owned():
                    raise ConnectionError("Diagnostic ownership changed.")
        except BaseException as error:
            self.clear()
            await finish_cleanup(self._stop(client))
            if not isinstance(error, Exception):
                raise
            return
        self._client, self._source = client, uuid.uuid4().hex
        self._watch = asyncio.create_task(self._monitor(client))

    def _register(self, client: CDPClient, source: str) -> None:
        def sent(info: RequestWillBeSentEvent, session_id: str | None = None) -> None:
            kind = info.get("type", "Other")
            if session_id == source and kind not in _UNHELD and self._owned():
                top = self._binding[1] if self._binding else None
                document = kind == "Document" and info.get("frameId") == top
                self._requests.started(info["requestId"], document=document)

        def finished(info: LoadingFinishedEvent, session_id: str | None = None) -> None:
            if session_id == source:
                self._requests.ended(info["requestId"])

        def response(info: ResponseReceivedEvent, session_id: str | None = None) -> None:
            status = info["response"]["status"]
            if session_id == source and 400 <= status <= 599:
                self._record("http", resource=info["type"], status=status)

        def failed(info: LoadingFailedEvent, session_id: str | None = None) -> None:
            if session_id == source:
                self._requests.ended(info["requestId"])
                self._record("network", resource=info["type"])

        def console(info: ConsoleAPICalledEvent, session_id: str | None = None) -> None:
            level = info["type"]
            if session_id == source and level in {"warning", "error", "assert"}:
                self._record("console", level=level)

        def exception(info: ExceptionThrownEvent, session_id: str | None = None) -> None:
            if session_id == source:
                remote = info["exceptionDetails"].get("exception", {})
                name = remote.get("className", "")
                self._record("exception", error_class=name if name in _CLASSES else "Error")

        client.register.Network.requestWillBeSent(sent)
        client.register.Network.loadingFinished(finished)
        client.register.Network.responseReceived(response)
        client.register.Network.loadingFailed(failed)
        client.register.Runtime.consoleAPICalled(console)
        client.register.Runtime.exceptionThrown(exception)

    def _record(
        self,
        kind: str,
        *,
        resource: str = "",
        status: int | None = None,
        level: str = "",
        error_class: str = "",
    ) -> None:
        if not self._owned():
            return
        resource = resource if resource in _RESOURCES else "Other" if resource else ""
        key = (kind, resource, status, level, error_class)
        if self._events >= 200 or (key not in self._rows and len(self._rows) >= 50):
            self._omitted += 1
            return
        self._events += 1
        if key in self._rows:
            row = self._rows[key]
            self._rows[key] = row.model_copy(update={"count": row.count + 1})
        else:
            self._rows[key] = DiagnosticEntry.model_validate(
                {
                    "kind": kind,
                    "resource": resource,
                    "status": status,
                    "level": level,
                    "error_class": error_class,
                }
            )

    def traffic(self) -> Traffic | None:
        """The bound tab's requests since this observer attached; None unless it still observes
        the tab in front."""
        listening = self._client is not None and self._listening(self._client)
        return self._requests.traffic() if listening and self._owned() else None

    async def read(self) -> BrowserDiagnostics:
        """Inspect the current observer without reloading or retrying any website action."""
        await self.bind(self._started())
        return self.status()

    def status(self) -> BrowserDiagnostics:
        """Return classified counters; stale ownership makes observations unavailable."""
        available = self._client is not None and self._listening(self._client) and self._owned()
        return BrowserDiagnostics(
            available=available,
            source_id=self._source if available else "",
            entries=list(self._rows.values()) if available else [],
            omitted=self._omitted if available else 0,
            limitation=_LIMITATION if available else "Diagnostics unavailable. " + _LIMITATION,
        )

    @staticmethod
    def _listening(client: CDPClient) -> bool:
        reader = client._message_handler_task  # pyright: ignore[reportPrivateUsage] - browser_use's CDP client exposes no other way to see its reader stop
        return client.ws is not None and reader is not None and not reader.done()

    async def _monitor(self, client: CDPClient) -> None:
        try:
            while self._owned():
                if not self._listening(client):
                    break
                await asyncio.sleep(0.1)
        finally:
            self.clear()
            if self._client is client:
                self._client = None
            await finish_cleanup(self._stop(client))

    @staticmethod
    async def _stop(client: CDPClient) -> None:
        with contextlib.suppress(Exception):
            async with asyncio.timeout(0.5):
                await client.stop()

    async def close(self) -> None:
        """Fence before cancelling, then drain the monitor/socket through repeated cancellation."""
        self.clear()
        watcher, self._watch = self._watch, None
        client, self._client = self._client, None

        async def cleanup() -> None:
            if watcher is not None:
                watcher.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await watcher
            elif client is not None:
                await self._stop(client)

        await finish_cleanup(cleanup())
