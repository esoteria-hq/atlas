"""Cancellation drains SDK work and ends temporary native-dialog inspection before return."""

import asyncio
from pathlib import Path
from typing import Any

import pytest
from browser_use import BrowserSession
from browser_use.browser.events import NavigateToUrlEvent
from cdp_use import CDPClient

from cloud_computer.browser import Browser


def test_repeated_cancellation_still_closes_native_dialog_inspection(
    tmp_path: Path, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    original, send = BrowserSession.on_NavigateToUrlEvent, CDPClient.send_raw
    fault = False
    inspected = False
    entered, cleaning, finish = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def navigation(session: BrowserSession, event: NavigateToUrlEvent) -> None:
        if not fault:
            await original(session, event)
            return
        entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            cleaning.set()
            await finish.wait()

    async def chrome(
        client: CDPClient, method: str, params: Any = None, session_id: str | None = None
    ) -> dict[str, Any]:
        nonlocal inspected
        if fault and method == "Debugger.disable":
            inspected = True
        return await send(client, method, params, session_id)

    navigation.__name__ = "on_NavigateToUrlEvent"
    monkeypatch.setattr(BrowserSession, "on_NavigateToUrlEvent", navigation)
    monkeypatch.setattr(CDPClient, "send_raw", chrome)

    async def exercise() -> None:
        nonlocal fault, inspected
        browser = Browser(tmp_path, headless=True)
        try:
            await browser.start()
            await browser.navigate(f"{pages}/form.html")
            fault = True
            operation = asyncio.create_task(browser.navigate(f"{pages}/next.html"))
            await asyncio.wait_for(entered.wait(), 5)
            inspected = False
            operation.cancel()
            try:
                await asyncio.wait_for(cleaning.wait(), 2)
                operation.cancel()
                await asyncio.sleep(0)
            finally:
                finish.set()
            with pytest.raises(asyncio.CancelledError):
                await operation
            assert inspected, "A cancelled action retained its native dialog debugger"
        finally:
            fault = False
            finish.set()
            await browser.close()

    asyncio.run(exercise())
