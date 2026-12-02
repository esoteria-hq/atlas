"""A closed browser leaves no browser-use event bus running, so the service can shut down."""

import asyncio
import contextlib
import os
import signal
import threading
from collections.abc import AsyncIterable, Iterable
from pathlib import Path
from typing import Any

import pytest
from browser_use import BrowserSession
from bubus import BaseEvent  # pyright: ignore[reportMissingTypeStubs] - bubus ships no type stubs
from bubus.service import (  # pyright: ignore[reportMissingTypeStubs] - bubus ships no type stubs
    QueueShutDown,
)
from cdp_use import CDPClient
from websockets.asyncio.client import ClientConnection
from websockets.typing import Data

from cloud_computer import browser as driver
from cloud_computer.browser import Browser
from cloud_computer.browsers import Browsers
from tests.test_working_a_page import ref_of


class LateChromeEvent(BaseEvent[None]):
    """What Chrome reports after browser-use stopped listening, e.g. a tab it closed."""


def test_an_event_after_the_session_stops_never_keeps_the_service_from_shutting_down(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # bubus starts a stopped bus again on any dispatch, and its loop swallows the cancel that
    # ends `asyncio.run`, so a bus left running holds the service's shutdown forever.
    stop = BrowserSession.stop

    async def stop_then_hear_chrome(session: BrowserSession) -> None:
        stopped = session.event_bus
        await stop(session)
        # Chrome's callback never hears the stopped bus refuse the event; the bus runs again.
        with contextlib.suppress(QueueShutDown):
            stopped.dispatch(LateChromeEvent())
        session.event_bus.dispatch(LateChromeEvent())

    monkeypatch.setattr(BrowserSession, "stop", stop_then_hear_chrome)
    failures: list[BaseException] = []

    def serve_then_shut_down() -> None:
        async def exercise() -> None:
            browser = driver.Browser(tmp_path, headless=True)
            try:
                await browser.start()
            finally:
                await browser.close()

        try:
            asyncio.run(exercise())
        except BaseException as failure:  # noqa: BLE001 - reported by the test thread below
            failures.append(failure)

    shutdown = threading.Thread(target=serve_then_shut_down, daemon=True)
    shutdown.start()
    shutdown.join(timeout=30)
    assert not shutdown.is_alive(), "The service's event loop never finished shutting down."
    assert failures == []


def test_repeated_cancellation_finishes_observer_and_attachment_cleanup(
    tmp_path: Path, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def exercise() -> None:
        send, stop = CDPClient.send_raw, CDPClient.stop
        observers: list[CDPClient] = []
        reached, finish = asyncio.Event(), asyncio.Event()

        async def recorded(
            client: CDPClient, method: str, params: Any = None, session_id: str | None = None
        ) -> dict[str, Any]:
            result = await send(client, method, params, session_id)
            if method == "Browser.setDownloadBehavior" and params.get("behavior") == "allowAndName":
                observers.append(client)
            return result

        async def gated(client: CDPClient) -> None:
            if client in observers:
                reached.set()
                await finish.wait()
            await stop(client)

        monkeypatch.setattr(CDPClient, "send_raw", recorded)
        monkeypatch.setattr(CDPClient, "stop", gated)
        browser = Browser(tmp_path, headless=True)
        try:
            await browser.start()
            page = await browser.navigate(f"{pages}/attachments.html")
            file = tmp_path / "work" / "selected.txt"
            file.write_text("Selected bytes")
            await browser.upload(ref_of(page.model_dump(), "file", "Attachments"), str(file))
            closing = asyncio.create_task(browser.close())
            await asyncio.wait_for(reached.wait(), 5)
            closing.cancel()
            await asyncio.sleep(0)
            closing.cancel()
            finish.set()
            with pytest.raises(asyncio.CancelledError):
                await closing
            assert not any(path.is_file() for path in (tmp_path / "upload-staging").rglob("*"))
        finally:
            finish.set()
            await browser.close()

    asyncio.run(exercise())


def test_cancelled_replacement_finishes_teardown_through_repeated_cancellation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def exercise() -> None:
        browsers = Browsers(
            tmp_path,
            headless=True,
            chrome=None,
            give_up_after=25,
            wait_for_turn=5,
            holder_quiet_after=30,
            parked_for=60,
        )
        start, send = BrowserSession.start, ClientConnection.send
        started, closing, finish = asyncio.Event(), asyncio.Event(), asyncio.Event()
        process_ids: list[int] = []

        async def held_start(session: BrowserSession) -> None:
            await start(session)
            processes = await session.cdp_client.send.SystemInfo.getProcessInfo()
            process_ids.append(
                next(int(p["id"]) for p in processes["processInfo"] if p["type"] == "browser")
            )
            started.set()
            await asyncio.Event().wait()

        async def held_send(
            socket: ClientConnection,
            message: Data | Iterable[Data] | AsyncIterable[Data],
            text: bool | None = None,
        ) -> None:
            if isinstance(message, str) and '"Browser.close"' in message:
                closing.set()
                await finish.wait()
            await send(socket, message, text=text)

        async def select() -> None:
            async with browsers.select("cancelled-replacement"):
                pass

        try:
            async with browsers.select("cancelled-replacement") as owned:
                await owned.browser.close()
            monkeypatch.setattr(BrowserSession, "start", held_start)
            monkeypatch.setattr(ClientConnection, "send", held_send)
            request = asyncio.create_task(select())
            await asyncio.wait_for(started.wait(), 10)
            request.cancel()
            await asyncio.wait_for(closing.wait(), 5)
            request.cancel()
            await asyncio.sleep(0)
            finish.set()
            with pytest.raises(asyncio.CancelledError):
                await request
            with pytest.raises(ProcessLookupError):
                os.kill(process_ids[0], 0)
        finally:
            finish.set()
            await browsers.close()
            for pid in process_ids:
                with contextlib.suppress(ProcessLookupError):
                    os.kill(pid, signal.SIGKILL)

    asyncio.run(exercise())
