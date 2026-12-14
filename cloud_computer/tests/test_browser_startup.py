"""Browser startup closes its owned driver and Chrome after any failed attachment."""

import asyncio
import json
from pathlib import Path

import httpx
import pytest
import websockets
from browser_use import BrowserSession

from cloud_computer import browser as driver
from cloud_computer.browser_startup import session_for, stop_for_good

_TARGET = "A" * 32
DETACHED = (
    "Failed to establish CDP connection to browser: Failed to get session for initial target "
    f"{_TARGET}: Target {_TARGET} not found - may have detached or never existed"
)


class Session:
    def __init__(self, error: BaseException | None, url: str) -> None:
        self.error = error
        self.url = url
        self.background: asyncio.Task[object] | None = None
        self.stopped = 0

    async def start(self) -> None:
        self.background = asyncio.create_task(asyncio.Event().wait())
        await asyncio.sleep(0)
        if self.error is not None:
            raise self.error

    async def stop(self) -> None:
        self.stopped += 1
        if self.background is not None:
            self.background.cancel()
            await asyncio.gather(self.background, return_exceptions=True)


def scripted(monkeypatch: pytest.MonkeyPatch, errors: list[BaseException | None]) -> list[Session]:
    created: list[Session] = []

    attempts: dict[int, Session] = {}
    original_stop = BrowserSession.stop

    async def start(session: BrowserSession) -> None:
        assert session.cdp_url is not None
        current = Session(errors[len(created)], session.cdp_url)
        created.append(current)
        attempts[id(session)] = current
        await current.start()

    async def stop(session: BrowserSession) -> None:
        if current := attempts.get(id(session)):
            await current.stop()
        await original_stop(session)

    monkeypatch.setattr(BrowserSession, "start", start)
    monkeypatch.setattr(BrowserSession, "stop", stop)
    return created


async def closed(created: list[Session]) -> None:
    assert all(session.background is not None and session.background.done() for session in created)
    async with httpx.AsyncClient() as client:
        with pytest.raises(httpx.ConnectError):
            await client.get(created[-1].url + "/json/version")


@pytest.mark.parametrize(
    "error",
    [ValueError("policy refused"), RuntimeError("CDP protocol error"), RuntimeError(DETACHED)],
)
def test_failed_startup_still_closes_the_owned_session_and_chrome(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    created = scripted(monkeypatch, [error])

    async def exercise() -> None:
        browser = driver.Browser(tmp_path, headless=True)
        try:
            with pytest.raises(type(error), match=str(error)):
                await browser.start()
            await browser.close()
            assert len(created) == 1 and created[0].stopped == 1
            await closed(created)
        finally:
            await browser.close()
            for session in created:
                await session.stop()

    asyncio.run(exercise())


def test_detached_target_fails_in_flight_cdp_requests_immediately(tmp_path: Path) -> None:
    async def exercise() -> None:
        page_target = "P" * 32
        page_session = "S-PAGE"
        child_session = "S-CHILD"

        async def handle(ws: websockets.ServerConnection) -> None:
            async for raw in ws:
                msg = json.loads(raw)
                mid = msg["id"]
                method = msg["method"]
                if method == "Target.getTargets":
                    result: dict[str, object] = {
                        "targetInfos": [
                            {
                                "targetId": page_target,
                                "type": "page",
                                "title": "",
                                "url": "about:blank",
                                "attached": True,
                                "canAccessOpener": False,
                            }
                        ]
                    }
                    await ws.send(json.dumps({"id": mid, "result": result}))
                elif method == "Target.attachToTarget":
                    await ws.send(json.dumps({"id": mid, "result": {"sessionId": page_session}}))
                    await ws.send(
                        json.dumps(
                            {
                                "method": "Target.attachedToTarget",
                                "params": {
                                    "sessionId": page_session,
                                    "targetInfo": {
                                        "targetId": page_target,
                                        "type": "page",
                                        "title": "",
                                        "url": "about:blank",
                                        "attached": True,
                                        "canAccessOpener": False,
                                    },
                                    "waitingForDebugger": False,
                                },
                            }
                        )
                    )
                elif method == "Page.createIsolatedWorld" and msg.get("sessionId") == child_session:
                    await ws.send(
                        json.dumps(
                            {
                                "method": "Target.detachedFromTarget",
                                "params": {"sessionId": child_session},
                            }
                        )
                    )
                else:
                    await ws.send(json.dumps({"id": mid, "result": {}}))

        async with websockets.serve(handle, "127.0.0.1", 0) as server:
            port = int(next(iter(server.sockets)).getsockname()[1])
            session = session_for(f"ws://127.0.0.1:{port}", tmp_path / "downloads")
            session._previous_page = page_target  # pyright: ignore[reportPrivateUsage] - seeds the target reconnect_existing reattaches
            try:
                await session.reconnect_existing()
                async with asyncio.timeout(1.0):
                    with pytest.raises(RuntimeError, match="detached"):
                        await session.cdp_client.send.Page.createIsolatedWorld(
                            params={"frameId": "F-1", "worldName": "atlas-credential-check"},
                            session_id=child_session,
                        )
            finally:
                session._intentional_stop = True  # pyright: ignore[reportPrivateUsage] - skips background reconnect on test teardown
                await session._clear_connection()  # pyright: ignore[reportPrivateUsage] - closes the test CDP client cleanly
                await stop_for_good(session.event_bus)

    asyncio.run(exercise())
