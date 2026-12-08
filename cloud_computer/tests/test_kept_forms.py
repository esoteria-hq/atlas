"""KeptForms preserves forms across snapshot races, quick window closes, and reopen failures."""

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, cast

import pytest

from cloud_computer.browser_screen import FormField, TabForm
from cloud_computer.browsers import Browsers
from cloud_computer.idle_closing import IdleClosing
from cloud_computer.kept_forms import KeptForms
from cloud_computer.owned_browser import OwnedBrowser
from cloud_computer.screen import Control
from cloud_computer.this_computer import ThisComputer
from cloud_computer.turns import Turns

FORM = TabForm(
    url="https://acme.example/form",
    fields=[
        FormField(
            tag="input",
            type="text",
            id="name",
            name="name",
            nth_named=0,
            nth_kind=0,
            value="Dana",
        )
    ],
    scroll_x=0,
    scroll_y=0,
)
EMPTY_FORM = TabForm(url="https://acme.example/form", fields=[], scroll_x=0, scroll_y=0)


class _StubScreen:
    def __init__(
        self, form: TabForm | None, on_read: Callable[[], Awaitable[None]] | None = None
    ) -> None:
        self._form = form
        self._on_read = on_read
        self.filled: list[TabForm] = []

    async def form(self) -> TabForm | None:
        if self._on_read is not None:
            await self._on_read()
        return self._form

    async def fill(self, form: TabForm) -> None:
        self.filled.append(form)


class _StubBrowser:
    def __init__(
        self,
        *,
        form: TabForm | None = None,
        on_read: Callable[[], Awaitable[None]] | None = None,
        start_error: Exception | None = None,
    ) -> None:
        self.running = True
        self.live_url = "https://acme.example/form"
        self.page_url = "https://acme.example/form"
        self.screen = _StubScreen(form, on_read=on_read)
        self._start_error = start_error
        self.held_fills: dict[str, str] | None = None

    async def start(self) -> None:
        if self._start_error is not None:
            raise self._start_error

    def invalidate(self) -> None:
        pass

    async def close(self) -> None:
        self.running = False

    def watch_exit(self, _callback: object) -> None:
        pass

    def checkpoint(self) -> None:
        pass

    async def save_sign_ins(self) -> None:
        pass

    def set_downloads(self, _downloads: object) -> None:
        pass

    def has_parked(self) -> bool:
        return False

    def has_private_fills(self) -> bool:
        return False


def _entry(browser: _StubBrowser, *, shown: bool = True) -> OwnedBrowser:
    return OwnedBrowser(
        task_id="t1",
        browser=cast(Any, browser),
        control=Control(),
        turns=Turns(),
        mutex=asyncio.Lock(),
        used=0.0,
        shown=shown,
    )


def _browsers(tmp_path: Path) -> Browsers:
    fake_chrome = tmp_path / "fake-chrome"
    fake_chrome.write_text("#!/bin/sh\necho 'Chromium 130.0.0.0'\n")
    fake_chrome.chmod(0o755)
    browsers = Browsers(
        tmp_path,
        headless=True,
        this_computer=ThisComputer(),
        chrome=fake_chrome,
        give_up_after=25.0,
        wait_for_turn=20.0,
        holder_quiet_after=120.0,
        parked_for=7200.0,
        idle_closing=IdleClosing(after=0.0, when_its_run_ends=True),
    )
    (browsers.root("t1") / "browser-profile").mkdir(parents=True)
    return browsers


def test_snapshot_shown_does_not_discard_kept_form_after_window_closes() -> None:
    forms = KeptForms()
    forms.keep("t1", FORM)
    entry_box: list[OwnedBrowser] = []

    async def close_mid_read() -> None:
        entry_box[0].closed_by_the_user = True

    entry = _entry(_StubBrowser(form=EMPTY_FORM, on_read=close_mid_read), shown=True)
    entry_box.append(entry)

    asyncio.run(forms.snapshot_shown(entry, set))

    assert forms.take("t1", set()) == FORM


def test_new_shown_browser_keeps_the_filled_form_for_an_immediate_close(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    browsers = _browsers(tmp_path)
    queue = iter([_StubBrowser(form=FORM), _StubBrowser(form=None), _StubBrowser(form=None)])
    made: list[_StubBrowser] = []

    def next_browser(*_args: object, **_kwargs: object) -> _StubBrowser:
        stub = next(queue)
        made.append(stub)
        return stub

    def ignore_exit(*_args: object, **_kwargs: object) -> None:
        pass

    monkeypatch.setattr(browsers, "_browser", next_browser)
    monkeypatch.setattr(browsers, "_hand_back_when_closed", ignore_exit)

    async def scenario() -> None:
        async with browsers.select("t1"):
            pass
        await browsers.close_idle()
        await browsers.show("t1")
        made[1].running = False
        await browsers.hide("t1")
        await browsers.close_idle()
        async with browsers.select("t1"):
            pass

    asyncio.run(scenario())

    assert made[1].screen.filled == [FORM]
    assert made[2].screen.filled == [FORM]


def test_reopen_restores_the_kept_form_when_starting_chrome_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    browsers = _browsers(tmp_path)
    queue = iter(
        [
            _StubBrowser(form=FORM),
            _StubBrowser(start_error=RuntimeError("chrome failed")),
            _StubBrowser(form=None),
        ]
    )
    made: list[_StubBrowser] = []

    def next_browser(*_args: object, **_kwargs: object) -> _StubBrowser:
        stub = next(queue)
        made.append(stub)
        return stub

    def ignore_exit(*_args: object, **_kwargs: object) -> None:
        pass

    monkeypatch.setattr(browsers, "_browser", next_browser)
    monkeypatch.setattr(browsers, "_hand_back_when_closed", ignore_exit)

    async def scenario() -> None:
        async with browsers.select("t1"):
            pass
        with pytest.raises(RuntimeError, match="chrome failed"):
            await browsers.show("t1")
        await browsers.show("t1")

    asyncio.run(scenario())

    assert made[2].screen.filled == [FORM]
