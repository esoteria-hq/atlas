"""A separately owned, bounded, value-free console/network failure observer for one live tab."""

import asyncio
import contextlib
import uuid
from collections.abc import Callable

from cdp_use import CDPClient
from cdp_use.cdp.network.events import LoadingFailedEvent, ResponseReceivedEvent
from cdp_use.cdp.runtime.events import ConsoleAPICalledEvent, ExceptionThrownEvent

from cloud_computer.async_cleanup import finish_cleanup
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
_CLASSES = {
    "Error",
    "TypeError",
    "RangeError",
    "ReferenceError",
    "SyntaxError",
    "URIError",
    "EvalError",
}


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

    def clear(self) -> None:
        """Fence synchronous callbacks immediately; asynchronous close drains the owned socket."""
        self._authority = None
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
        def response(info: ResponseReceivedEvent, session_id: str | None = None) -> None:
            status = info["response"]["status"]
            if session_id == source and 400 <= status <= 599:
                self._record("http", resource=info["type"], status=status)

        def failed(info: LoadingFailedEvent, session_id: str | None = None) -> None:
            if session_id == source:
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
