"""KeptForms preserves forms across snapshot races, quick window closes, and reopen failures."""

import asyncio
from pathlib import Path
from typing import Any, cast

import pytest

from cloud_computer.browser_screen import FormField, TabForm
from cloud_computer.browsers import Browsers
from cloud_computer.kept_forms import KeptForms
from cloud_computer.owned_browser import OwnedBrowser
from cloud_computer.screen import Control
from cloud_computer.turns import Turns

FORM = TabForm(
    url="https://acme.example/form",
    fields=[
        FormField(
            tag="input", type="text", id="name", name="name", nth_named=0, nth_kind=0, value="Dana"
        )
    ],
    scroll_x=0,
    scroll_y=0,
)
EMPTY_FORM = TabForm(url="https://acme.example/form", fields=[], scroll_x=0, scroll_y=0)


class _StubScreen:
    def __init__(self, form: TabForm | None, on_read: Any = None) -> None:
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
        on_read: Any = None,
        start_error: Exception | None = None,
    ) -> None:
        self.running = True
        self.live_url = "https://acme.example/form"
        self.page_url = "https://acme.example/form"
        self.screen = _StubScreen(form, on_read=on_read)
        self._start_error = start_error

    async def start(self) -> None:
        if self._start_error is not None:
            raise self._start_error

    def invalidate(self) -> None:
        pass

    async def close(self) -> None:
        self.running = False

    def watch_exit(self, _callback: Any) -> None:
        pass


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


def _browsers(tmp_path: Path) -> Browsers:
    return Browsers(
        tmp_path,
        headless=True,
        chrome=None,
        give_up_after=25.0,
        wait_for_turn=20.0,
        holder_quiet_after=120.0,
        parked_for=7200.0,
    )


def test_new_shown_browser_keeps_the_filled_form_for_an_immediate_close(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    browsers = _browsers(tmp_path)
    browsers._kept_forms.keep("t1", FORM)
    stub = _StubBrowser()
    monkeypatch.setattr(browsers, "_browser", lambda *_args, **_kwargs: stub)
    monkeypatch.setattr(browsers, "_hand_back_when_closed", lambda *_args, **_kwargs: None)

    asyncio.run(browsers._new("t1", shown=True))

    assert stub.screen.filled == [FORM]
    assert browsers._kept_forms.take("t1", set()) == FORM


def test_reopen_restores_the_kept_form_when_starting_chrome_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    browsers = _browsers(tmp_path)
    (browsers.root("t1") / "browser-profile").mkdir(parents=True)
    browsers._kept_forms.keep("t1", FORM)
    current = _StubBrowser(form=None)
    current.running = False
    entry = _entry(current, shown=True)
    failing = _StubBrowser(start_error=RuntimeError("chrome failed"))
    monkeypatch.setattr(browsers, "_browser", lambda *_args, **_kwargs: failing)

    with pytest.raises(RuntimeError, match="chrome failed"):
        asyncio.run(browsers._reopen(entry, "t1", shown=False))

    assert browsers._kept_forms.take("t1", set()) == FORM
