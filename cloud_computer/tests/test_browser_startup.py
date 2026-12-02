"""Browser startup closes its owned driver and Chrome after any failed attachment."""

import asyncio
from pathlib import Path

import httpx
import pytest
from browser_use import BrowserSession

from cloud_computer import browser as driver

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

    # Fault the external SDK lifecycle, keeping Atlas's real readiness/dialog owner intact.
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
