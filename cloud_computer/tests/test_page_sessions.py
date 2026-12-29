"""One Chrome session per tab for page calls, however long the task: each step used to leave more of
them attached, and Chrome sends every page event to every one (a 92-step task held over 500)."""

import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest
from cdp_use import CDPClient

from cloud_computer.browser import Browser
from cloud_computer.browser_errors import RepTookOver
from cloud_computer.browser_startup import ReadySession
from cloud_computer.page_calls import evaluate


@asynccontextmanager
async def browsing(folder: Path) -> AsyncGenerator[tuple[Browser, ReadySession]]:
    browser = Browser(folder, headless=True)
    try:
        await browser.start()
        yield browser, browser._started()  # pyright: ignore[reportPrivateUsage] - the driver session whose attachments these tests count
    finally:
        await browser.close()


def attached(session: ReadySession) -> set[str]:
    """The sessions Chrome holds on the tab in front."""
    assert session.session_manager is not None and session.agent_focus_target_id is not None
    on = session.session_manager.get_all_sessions_for_target(session.agent_focus_target_id)
    return {each.session_id for each in on}


async def page_session(session: ReadySession) -> str:
    return await (await session.must_get_current_page()).session_id


def test_a_long_task_attaches_no_more_sessions_to_its_tab(tmp_path: Path, pages: str) -> None:
    async def exercise() -> None:
        async with browsing(tmp_path) as (browser, session):
            await browser.navigate(pages + "/form.html")
            first = attached(session)
            for address in ("/pricing.html", "/form.html", "/pricing.html"):
                await browser.navigate(pages + address)
                await browser.scroll("down")
                await browser.read()
                await browser.set_pages_state("frozen")
                await browser.set_pages_state("active")
                await browser.snapshot()
            assert attached(session) == first

    asyncio.run(exercise())


def test_a_tab_moved_to_another_site_is_still_checked_on_its_session(
    tmp_path: Path, pages: str
) -> None:
    """Chrome gives the other site's page a new process; the privacy check must see that page."""

    async def exercise() -> None:
        async with browsing(tmp_path) as (browser, session):
            await browser.navigate(pages + "/form.html")
            kept = await page_session(session)
            elsewhere = pages.replace("127.0.0.1", "localhost")
            assert (await browser.navigate(elsewhere + "/pricing.html")).title == "Acme pricing"
            with pytest.raises(RepTookOver):
                await browser.navigate(elsewhere + "/filled-credential.html")
            assert (await browser.navigate(pages + "/pricing.html")).title == "Acme pricing"
            assert await page_session(session) == kept

    asyncio.run(exercise())


def test_a_crashed_or_closed_tab_is_never_answered_from_its_old_session(
    tmp_path: Path, pages: str
) -> None:
    async def exercise() -> None:
        async with browsing(tmp_path) as (browser, session):
            await browser.navigate(pages + "/pricing.html")
            crashed = await page_session(session)
            crash = session.cdp_client.send.Page.crash(session_id=crashed)
            with pytest.raises((TimeoutError, RuntimeError)):
                await asyncio.wait_for(crash, 1)
            page = await browser.snapshot()
            assert page.title == "Acme pricing" and "stopped answering" in str(page.notice)
            replaced = await page_session(session)
            await browser.navigate(pages + "/form.html", new_tab=True)
            await browser.close_tab(1)
            assert (await browser.snapshot()).title == "Lead form"
            assert len({crashed, replaced, await page_session(session)}) == 3

    asyncio.run(exercise())


def test_a_reconnected_driver_attaches_a_new_page_session(tmp_path: Path, pages: str) -> None:
    async def exercise() -> None:
        async with browsing(tmp_path) as (browser, session):
            await browser.navigate(pages + "/pricing.html")
            lost = await page_session(session)
            await session.reconnect_existing()
            assert (await browser.snapshot()).title == "Acme pricing"
            assert await page_session(session) != lost

    asyncio.run(exercise())


def test_an_interrupted_attachment_is_not_kept_for_the_next_page_call(
    tmp_path: Path, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    send = CDPClient.send_raw
    stalled: list[str | None] = []

    async def stalls_once(
        client: CDPClient, method: str, params: Any = None, session_id: str | None = None
    ) -> dict[str, Any]:
        if armed and method == "DOM.enable" and not stalled:
            stalled.append(session_id)
            await asyncio.Event().wait()
        return await send(client, method, params, session_id)

    armed = False

    async def exercise() -> None:
        nonlocal armed
        async with browsing(tmp_path) as (browser, session):
            await browser.navigate(pages + "/pricing.html", new_tab=True)
            await session.reconnect_existing()
            armed = True
            monkeypatch.setattr(CDPClient, "send_raw", stalls_once)
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(page_session(session), 1)
            both = [await session.must_get_current_page() for _ in range(2)]
            titles = await asyncio.gather(
                *(evaluate(page, "() => document.title") for page in both)
            )
            assert titles == ["Acme pricing"] * 2
            assert await page_session(session) not in stalled

    asyncio.run(exercise())
