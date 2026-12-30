"""PageLens clears per-tab chooser and dialog state when the active tab is destroyed or detached."""

from __future__ import annotations

import pytest

from cloud_computer.page_screen_lens import Fit, PageLens, Sight
from tests.fake_lens import FakeBrowser, RecordingCDPClient

HELD_TAB_1 = Sight(tab="tab-1", fit=Fit(900, 600, 1.0), focused=True, picture=(900, 600))
HELD_TAB_2 = Sight(tab="tab-2", fit=Fit(900, 600, 1.0), focused=True, picture=(900, 600))


async def _lens_on_tab_1(chrome: RecordingCDPClient) -> PageLens:
    lens = PageLens(
        FakeBrowser(),
        chrome,
        on_frame=lambda _jpeg, _page: None,
        on_opened=lambda _tab, _opener: None,
        on_closed=lambda _tab, _opener: None,
    )
    lens.pages["tab-1"] = None
    lens.pages["tab-2"] = None
    await lens.aim(HELD_TAB_1)
    chrome.calls.clear()
    return lens


@pytest.mark.anyio
async def test_destroyed_active_tab_clears_file_chooser_and_dialog_state() -> None:
    chrome = RecordingCDPClient()
    lens = await _lens_on_tab_1(chrome)
    lens._file_chooser_opened({"backendNodeId": 42, "mode": "selectSingle"}, "sess-1")  # pyright: ignore[reportPrivateUsage] - stands in for the event Chrome sends
    lens._dialog_opening({"type": "alert"}, "sess-1")  # pyright: ignore[reportPrivateUsage] - stands in for the event Chrome sends
    assert lens.chooser_node_id == 42
    assert lens.dialog_open is True

    lens._destroyed({"targetId": "tab-1"}, None)  # pyright: ignore[reportPrivateUsage] - stands in for the event Chrome sends

    assert lens.chooser_node_id is None
    assert lens.dialog_open is False

    await lens.aim(HELD_TAB_2)
    chrome.calls.clear()
    attached = await lens.attach_files(["/tmp/report.pdf"])
    assert attached is False
    assert "DOM.setFileInputFiles" not in chrome.methods


@pytest.mark.anyio
async def test_detached_active_tab_clears_file_chooser_state() -> None:
    chrome = RecordingCDPClient()
    lens = await _lens_on_tab_1(chrome)
    lens._file_chooser_opened({"backendNodeId": 99, "mode": "selectSingle"}, "sess-1")  # pyright: ignore[reportPrivateUsage] - stands in for the event Chrome sends
    assert lens.chooser_node_id == 99

    lens._detached({"sessionId": "sess-1"}, None)  # pyright: ignore[reportPrivateUsage] - stands in for the event Chrome sends

    assert lens.chooser_node_id is None

    await lens.aim(HELD_TAB_2)
    chrome.calls.clear()
    attached = await lens.attach_files(["/tmp/report.pdf"])
    assert attached is False
    assert "DOM.setFileInputFiles" not in chrome.methods
