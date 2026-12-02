"""A live CDP target remains usable while Chrome finishes its child-attachment setup."""

import asyncio
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlsplit

import httpx
import pytest
from cdp_use import CDPClient

from cloud_computer import browser_startup
from cloud_computer.browser import Browser
from cloud_computer.browser_errors import PageStuck
from tests import page_view


@dataclass
class AttachmentDelay:
    seconds: float
    active: bool = True
    sessions: list[str] = field(default_factory=list[str])


def delay_attachment(monkeypatch: pytest.MonkeyPatch, delay: AttachmentDelay) -> None:
    send = CDPClient.send_raw

    async def delayed(
        client: CDPClient,
        method: str,
        params: Any = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        if delay.active and method == "Target.setAutoAttach" and session_id:
            delay.sessions.append(session_id)
            # The event has arrived, but browser-use does not publish the target until this
            # per-session command completes. Chrome can answer other root commands meanwhile.
            await asyncio.sleep(delay.seconds)
        return await send(client, method, params, session_id)

    monkeypatch.setattr(CDPClient, "send_raw", delayed)


def test_start_waits_for_a_live_initial_target_to_be_published(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pages: str, caplog: pytest.LogCaptureFixture
) -> None:
    delay = AttachmentDelay(2.2)
    delay_attachment(monkeypatch, delay)

    async def exercise() -> None:
        browser = Browser(tmp_path, headless=True)
        try:
            await browser.start()
            page = await browser.navigate(pages + "/inmail.html")
            assert page.title == "Message Priya Rao"
            assert "Not sent" in page.snapshot
            assert delay.sessions
        finally:
            await browser.close()

    asyncio.run(exercise())
    assert not [
        record.getMessage()
        for record in caplog.records
        if "not found - may have detached or never existed" in record.getMessage()
        or "Failed to set up popup handling" in record.getMessage()
    ]


def test_parking_waits_for_its_fresh_tab_to_be_published(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pages: str, caplog: pytest.LogCaptureFixture
) -> None:
    # TabCreated's popup setup and SwitchTab each perform a separate fixed two-second lookup.
    delay = AttachmentDelay(4.2, active=False)
    delay_attachment(monkeypatch, delay)

    async def exercise() -> None:
        browser = Browser(tmp_path, headless=True)
        try:
            await browser.start()
            page = await browser.navigate(pages + "/inmail.html")
            send = page_view.ref(page.snapshot, "button", "Send")
            delay.active = True

            parked = await browser.park(send)

            assert parked.title == "Message Priya Rao"
            assert delay.sessions
            tabs = await browser.tabs()
            assert any(tab.url == "about:blank" for tab in tabs)
            assert any(tab.url == pages + "/inmail.html" for tab in tabs)
        finally:
            await browser.close()

    asyncio.run(exercise())
    assert not [
        record.getMessage()
        for record in caplog.records
        if "not found - may have detached or never existed" in record.getMessage()
        or "Failed to set up popup handling" in record.getMessage()
    ]


def test_unpublished_target_times_out_without_retry_and_cleans_its_transport(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    send = CDPClient.send_raw
    connections: list[CDPClient] = []
    attached: list[asyncio.Task[Any]] = []

    async def pending(
        client: CDPClient,
        method: str,
        params: Any = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        if method == "Target.setAutoAttach" and session_id:
            if client not in connections:
                connections.append(client)
            task = asyncio.current_task()
            assert task is not None
            attached.append(task)
            # Model a silent per-session command using the client's real outstanding-response
            # pool: stop() must release the wait just as it does for a lost Chrome response.
            request = -len(attached)
            response: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
            responses = cast(dict[int, asyncio.Future[Any]], cast(Any, client).pending_requests)
            responses[request] = response
            try:
                await response
            finally:
                responses.pop(request, None)
        return await send(client, method, params, session_id)

    monkeypatch.setattr(CDPClient, "send_raw", pending)
    monkeypatch.setattr(browser_startup, "_ATTACH_SECONDS", 0.1)

    async def exercise() -> None:
        browser = Browser(tmp_path, headless=True)
        try:
            with pytest.raises(PageStuck, match="did not finish attaching"):
                await browser.start()
        finally:
            await browser.close()
        assert len(connections) == 1
        assert attached and all(task.done() for task in attached)
        assert connections[0].ws is None
        address = urlsplit(connections[0].url)
        async with httpx.AsyncClient() as client:
            with pytest.raises(httpx.ConnectError):
                await client.get(f"http://{address.netloc}/json/version")

    asyncio.run(exercise())


def test_a_fresh_tab_attachment_timeout_preserves_the_held_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pages: str
) -> None:
    delay = AttachmentDelay(1, active=False)
    delay_attachment(monkeypatch, delay)

    async def exercise() -> None:
        browser = Browser(tmp_path, headless=True)
        try:
            await browser.start()
            page = await browser.navigate(pages + "/inmail.html")
            send = page_view.ref(page.snapshot, "button", "Send")
            delay.active = True
            monkeypatch.setattr(browser_startup, "_ATTACH_SECONDS", 0.05)

            with pytest.raises(PageStuck, match="did not finish attaching"):
                await browser.park(send)

            assert delay.sessions
            assert any(tab.url == pages + "/inmail.html" for tab in await browser.tabs())
        finally:
            await browser.close()

    asyncio.run(exercise())
