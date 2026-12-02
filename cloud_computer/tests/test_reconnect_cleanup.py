"""Transport faults during reconnect close replacements before another observation can resume."""

import asyncio
from pathlib import Path
from typing import Any

import pytest
from browser_use.browser.events import NavigateToUrlEvent
from cdp_use import CDPClient

from cloud_computer.browser_startup import process_event, session_for, stop_for_good
from cloud_computer.chrome import Chrome


@pytest.mark.parametrize(
    ("method", "failure"),
    [
        ("Target.setDiscoverTargets", "error"),
        ("Target.setAutoAttach", "error"),
        ("Target.setDiscoverTargets", "cancel"),
        ("Target.setAutoAttach", "cancel"),
        ("Target.setDiscoverTargets", "cleanup_cancel"),
    ],
)
def test_failed_reconnect_cleans_transport_and_allows_fresh_observation(
    tmp_path: Path, pages: str, monkeypatch: pytest.MonkeyPatch, method: str, failure: str
) -> None:
    blocked_method = method

    async def exercise() -> None:
        chrome = Chrome(tmp_path / "profile", headless=True)
        downloads = tmp_path / "downloads"
        downloads.mkdir()
        session = session_for(await chrome.start(), downloads)
        send, stop = CDPClient.send_raw, CDPClient.stop
        enabled = False
        reached, cleaning, finish = asyncio.Event(), asyncio.Event(), asyncio.Event()
        replacements: list[CDPClient] = []
        closed: list[CDPClient] = []

        async def faulty(
            client: CDPClient, method: str, params: Any = None, session_id: str | None = None
        ) -> dict[str, Any]:
            if enabled and method == blocked_method and session_id is None:
                if client not in replacements:
                    replacements.append(client)
                reached.set()
                if failure == "cancel":
                    await asyncio.Event().wait()
                raise ConnectionError("Controlled reconnect initialization failure")
            return await send(client, method, params, session_id)

        async def closing(client: CDPClient) -> None:
            if client in replacements and failure == "cleanup_cancel":
                cleaning.set()
                await finish.wait()
            await stop(client)
            closed.append(client)

        monkeypatch.setattr(CDPClient, "send_raw", faulty)
        monkeypatch.setattr(CDPClient, "stop", closing)
        try:
            await session.start()
            await process_event(session, NavigateToUrlEvent(url=f"{pages}/form.html"))
            # Drive one explicit reconnect, without the SDK scheduling a second on old-client close.
            session._intentional_stop = True  # pyright: ignore[reportPrivateUsage] - the test stops the session as browser_use's own stop marks it
            enabled = True
            reconnect = asyncio.create_task(session.reconnect())
            await asyncio.wait_for(reached.wait(), 5)
            if failure == "cancel":
                reconnect.cancel()
            if failure == "cleanup_cancel":
                try:
                    await asyncio.wait_for(cleaning.wait(), 1)
                    reconnect.cancel()
                    await asyncio.sleep(0)
                    reconnect.cancel()
                finally:
                    finish.set()
            with pytest.raises(asyncio.CancelledError if failure != "error" else ConnectionError):
                await reconnect
            assert replacements and replacements[0] in closed
            assert session.session_manager is None
            assert session.agent_focus_target_id is None
            enabled = False
            await session.reconnect()
            observed = await session.get_state_as_text()
            assert "New lead" in observed
        finally:
            enabled = False
            finish.set()
            await session.stop()
            await chrome.close()
            await stop_for_good(session.event_bus)

    asyncio.run(exercise())
