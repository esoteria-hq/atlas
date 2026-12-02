"""An external SDK's queued child cannot issue input after a timed-out HTTP action."""

import asyncio
import time
from pathlib import Path
from typing import Any

import pytest
from browser_use import BrowserSession
from browser_use.browser.events import NavigateToUrlEvent, SwitchTabEvent
from cdp_use import CDPClient

from tests.conftest import ASKER, service_on


def test_timeout_cancels_queued_sdk_input_before_private_takeover(
    data_dir: Path, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    navigate = BrowserSession.on_NavigateToUrlEvent
    switch = BrowserSession.on_SwitchTabEvent
    send = CDPClient.send_raw
    input_sent = False
    fault = False

    async def sdk_navigation(session: BrowserSession, event: NavigateToUrlEvent) -> None:
        if fault:
            session.event_bus.dispatch(SwitchTabEvent(target_id=None))
            await asyncio.sleep(5)
        else:
            await navigate(session, event)

    async def sdk_switch(session: BrowserSession, event: SwitchTabEvent) -> Any:
        if fault:
            await asyncio.sleep(0.5)
        return await switch(session, event)

    async def chrome(
        client: CDPClient,
        method: str,
        params: dict[str, Any] | None = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        nonlocal input_sent
        if fault and method == "Target.activateTarget":
            input_sent = True
        return await send(client, method, params, session_id)

    sdk_navigation.__name__ = "on_NavigateToUrlEvent"
    sdk_switch.__name__ = "on_SwitchTabEvent"
    # The SDK is an external dependency. Inject its queueing fault; all requests remain real HTTP.
    monkeypatch.setattr(BrowserSession, "on_NavigateToUrlEvent", sdk_navigation)
    monkeypatch.setattr(BrowserSession, "on_SwitchTabEvent", sdk_switch)
    monkeypatch.setattr(CDPClient, "send_raw", chrome)
    with service_on(data_dir) as service:
        opened = service.post("/browser/navigate", json={**ASKER, "url": pages + "/pricing.html"})
        assert opened.status_code == 200, opened.text
        fault = True
        timed_out = service.post("/browser/navigate", json={**ASKER, "url": pages + "/next.html"})
        assert timed_out.status_code == 504, timed_out.text
        assert service.post("/screen/take-over").status_code == 200
        time.sleep(0.75)
        assert not input_sent, "A cancelled SDK child issued browser input after the timeout"
        assert service.post("/browser/snapshot", json=ASKER).status_code == 409
        assert service.post("/screen/hand-back").status_code == 200
        fault = False
        recovered = service.post("/browser/navigate", json={**ASKER, "url": pages + "/next.html"})
        assert recovered.status_code == 200, recovered.text
        closing = time.monotonic()
    assert time.monotonic() - closing < 4.5, "Cancelled handlers kept the SDK bus busy on shutdown"
