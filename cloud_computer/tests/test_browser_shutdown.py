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
from cloud_computer.browser_screen import BrowserScreen, TabForm
from cloud_computer.browsers import Browsers
from cloud_computer.chrome import Chrome
from cloud_computer.idle_closing import IdleClosing
from tests.test_working_a_page import ref_of


class LateChromeEvent(BaseEvent[None]): ...


def test_an_event_after_the_session_stops_never_keeps_the_service_from_shutting_down(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # bubus restarts a stopped bus on any dispatch, and its loop swallows `asyncio.run`'s cancel.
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


def _singleton_pid(profile: Path) -> int | None:
    lock = profile / "SingletonLock"
    if not lock.is_symlink():
        return None
    _, sep, raw = os.readlink(lock).rpartition("-")
    return int(raw) if sep and raw.isdigit() else None


def test_cancelled_new_browser_during_form_fill_closes_chrome_and_keeps_form(
    tmp_path: Path, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def exercise() -> None:
        now = 1000.0
        browsers = Browsers(
            tmp_path,
            headless=True,
            chrome=None,
            give_up_after=25,
            wait_for_turn=5,
            holder_quiet_after=30,
            parked_for=60,
            idle_closing=IdleClosing(after=60.0, when_its_run_ends=True),
            clock=lambda: now,
        )
        task_id = "cancel-during-fill"
        profile = browsers.root(task_id) / "browser-profile"
        leaked_pid: int | None = None
        filling = asyncio.Event()
        real_fill = BrowserScreen.fill
        created: list[Browser] = []
        make_browser = browsers._browser  # pyright: ignore[reportPrivateUsage] - cleanup spy on red

        def tracked_browser(*args: Any, **kwargs: Any) -> Browser:
            made = make_browser(*args, **kwargs)
            created.append(made)
            return made

        monkeypatch.setattr(browsers, "_browser", tracked_browser)

        async def paused_fill(
            self: BrowserScreen, form: TabForm, *, for_at_most: float = 3.0
        ) -> None:
            filling.set()
            await asyncio.Event().wait()

        try:
            async with browsers.select(task_id, session_id="s1") as owned:
                page = await owned.browser.navigate(f"{pages}/form.html")
                await owned.browser.type(ref_of(page.model_dump(), "textbox", "Name"), "Ada")
                await owned.turns.release("s1")
            await browsers.close_idle()
            assert not browsers.running(task_id)

            monkeypatch.setattr(BrowserScreen, "fill", paused_fill)
            opening = asyncio.create_task(browsers.open_for_a_viewer(task_id))
            await asyncio.wait_for(filling.wait(), 15)
            leaked_pid = _singleton_pid(profile)
            assert leaked_pid is not None
            opening.cancel()
            with pytest.raises(asyncio.CancelledError):
                await opening

            with pytest.raises(ProcessLookupError):
                os.kill(leaked_pid, 0)

            monkeypatch.setattr(BrowserScreen, "fill", real_fill)
            async with browsers.select(task_id, session_id="s2") as reopened:
                form = await reopened.browser.screen.form()
                assert form is not None
                assert any(field.value == "Ada" for field in form.fields)
        finally:
            await browsers.close()
            for each in created:
                if each.running:
                    await each.close()
            if leaked_pid is not None:
                with contextlib.suppress(ProcessLookupError):
                    os.kill(leaked_pid, signal.SIGKILL)

    asyncio.run(exercise())


def test_close_still_stops_chrome_when_saving_sign_ins_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def exercise() -> None:
        browser = Browser(tmp_path, headless=True)
        pid: int | None = None
        try:
            await browser.start()
            pid = _singleton_pid(tmp_path / "browser-profile")
            assert pid is not None

            async def failing_save(*, closing: bool = False) -> None:
                raise RuntimeError("sign-ins write failed")

            monkeypatch.setattr(browser, "save_sign_ins", failing_save)
            with pytest.raises(RuntimeError, match="sign-ins write failed"):
                await browser.close()
            assert not browser.running
            with pytest.raises(ProcessLookupError):
                os.kill(pid, 0)
        finally:
            monkeypatch.undo()
            await browser.close()
            if pid is not None:
                with contextlib.suppress(ProcessLookupError):
                    os.kill(pid, signal.SIGKILL)

    asyncio.run(exercise())


def test_cancelled_idle_eviction_finishes_closing_chrome(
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
            limit=1,
        )
        evicted_pid: int | None = None
        closing, finish = asyncio.Event(), asyncio.Event()
        send = ClientConnection.send

        async def held_send(
            socket: ClientConnection,
            message: Data | Iterable[Data] | AsyncIterable[Data],
            text: bool | None = None,
        ) -> None:
            if isinstance(message, str) and '"Browser.close"' in message:
                closing.set()
                await finish.wait()
            await send(socket, message, text=text)

        async def select_second() -> None:
            async with browsers.select("evict-second", session_id="s2"):
                pass

        try:
            async with browsers.select("evict-first", session_id="s1") as owned:
                evicted_pid = _singleton_pid(browsers.root("evict-first") / "browser-profile")
                assert evicted_pid is not None
                await owned.turns.release("s1")
            monkeypatch.setattr(ClientConnection, "send", held_send)
            evicting = asyncio.create_task(select_second())
            await asyncio.wait_for(closing.wait(), 10)
            evicting.cancel()
            await asyncio.sleep(0)
            evicting.cancel()
            finish.set()
            with pytest.raises(asyncio.CancelledError):
                await evicting
            with pytest.raises(ProcessLookupError):
                os.kill(evicted_pid, 0)
        finally:
            finish.set()
            await browsers.close()
            if evicted_pid is not None:
                with contextlib.suppress(ProcessLookupError):
                    os.kill(evicted_pid, signal.SIGKILL)

    asyncio.run(exercise())


def test_start_recovers_leftover_chrome_holding_singleton_lock_without_port_file(
    tmp_path: Path,
) -> None:
    async def exercise() -> None:
        profile = tmp_path / "browser-profile"
        orphan = Chrome(profile, headless=True)
        replacement = Chrome(profile, headless=True)
        orphan_pid: int | None = None
        try:
            await orphan.start()
            orphan_pid = _singleton_pid(profile)
            assert orphan_pid is not None
            (profile / "DevToolsActivePort").unlink()

            cdp_url = await replacement.start()
            assert cdp_url.startswith("http://127.0.0.1:")
            with pytest.raises(ProcessLookupError):
                os.kill(orphan_pid, 0)
        finally:
            await replacement.close()
            if orphan_pid is not None:
                with contextlib.suppress(ProcessLookupError):
                    os.kill(orphan_pid, signal.SIGKILL)

    asyncio.run(exercise())
