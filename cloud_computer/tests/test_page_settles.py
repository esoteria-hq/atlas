"""After an action the page is read once it is quiet, with what the action changed."""

import time
from typing import Any

import pytest
from cdp_use import CDPClient
from fastapi.testclient import TestClient

from cloud_computer import browser_diagnostics
from cloud_computer.browser_settle import TabTraffic
from tests.conftest import ASKER
from tests.test_working_a_page import open_page, ref_of

Json = dict[str, Any]


def click(service: TestClient, page: Json, tag: str, text: str) -> Json:
    response = service.post("/browser/click", json={**ASKER, "ref": ref_of(page, tag, text)})
    assert response.status_code == 200, response.text
    return response.json()


def test_a_save_that_answers_later_is_read_after_it_lands(service: TestClient, pages: str) -> None:
    page = open_page(service, f"{pages}/settling.html")
    clicked = click(service, page, "button", "Save slowly")
    assert "Saved to the CRM" in clicked["snapshot"]
    assert clicked["change"] == "changed"


def test_a_save_still_settles_when_diagnostics_is_unreachable(
    service: TestClient, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Unreachable(CDPClient):
        async def start(self) -> None:
            raise ConnectionError("Controlled diagnostic connection loss")

    monkeypatch.setattr(browser_diagnostics, "CDPClient", Unreachable)
    page = open_page(service, f"{pages}/settling.html")
    clicked = click(service, page, "button", "Save slowly")
    assert "Saved to the CRM" in clicked["snapshot"]
    assert clicked["change"] == "changed"


def test_a_save_still_settles_after_an_oversized_console_error_disconnects_diagnostics(
    service: TestClient, pages: str
) -> None:
    page = open_page(service, f"{pages}/settling.html")
    clicked = click(service, page, "button", "Save after oversized log")
    assert "Saved after oversized log" in clicked["snapshot"]
    assert clicked["change"] == "changed"


def test_an_update_drawn_in_the_next_frame_is_read(service: TestClient, pages: str) -> None:
    page = open_page(service, f"{pages}/settling.html")
    clicked = click(service, page, "button", "Show next frame")
    assert "Shown next frame" in clicked["snapshot"]
    assert clicked["change"] == "changed"


def test_a_click_that_changes_nothing_says_no_change(service: TestClient, pages: str) -> None:
    page = open_page(service, f"{pages}/settling.html")
    clicked = click(service, page, "button", "Does nothing")
    assert clicked["change"] == "none"


def test_a_change_inside_a_same_site_frame_is_a_change(service: TestClient, pages: str) -> None:
    page = open_page(service, f"{pages}/settling.html")
    clicked = click(service, page, "button", "Update the frame")
    assert clicked["change"] == "changed"


def test_typing_in_a_field_is_a_change(service: TestClient, pages: str) -> None:
    page = open_page(service, f"{pages}/settling.html")
    typed = service.post(
        "/browser/type", json={**ASKER, "ref": ref_of(page, "textbox", "Note"), "text": "Call Dana"}
    )
    assert typed.status_code == 200, typed.text
    assert typed.json()["change"] == "changed"


def test_a_link_click_says_it_navigated(service: TestClient, pages: str) -> None:
    page = open_page(service, f"{pages}/settling.html")
    clicked = click(service, page, "link", "Next page")
    assert clicked["url"] == f"{pages}/next.html"
    assert clicked["change"] == "navigated"


def test_opening_a_page_says_it_navigated_and_a_read_says_nothing(
    service: TestClient, pages: str
) -> None:
    assert open_page(service, f"{pages}/settling.html")["change"] == "navigated"
    read = service.post("/browser/snapshot", json=ASKER)
    assert read.status_code == 200, read.text
    assert read.json().get("change") is None


def test_the_page_cannot_see_what_watches_it(service: TestClient, pages: str) -> None:
    page = open_page(service, f"{pages}/settling.html")
    first = click(service, page, "button", "Does nothing")
    counted = click(service, first, "button", "Count globals")
    assert "New globals: none" in counted["snapshot"]


def test_a_request_left_open_holds_the_read_only_briefly(service: TestClient, pages: str) -> None:
    page = open_page(service, f"{pages}/settling.html")
    started = time.monotonic()
    click(service, page, "button", "Start a long poll")
    assert time.monotonic() - started < 6


def test_a_page_whose_load_never_finishes_opens_once_parsed(
    service: TestClient, pages: str
) -> None:
    opened = service.post("/browser/navigate", json={**ASKER, "url": f"{pages}/pending-image.html"})
    assert opened.status_code == 200, opened.text
    assert "Standard: $14 per seat each month" in opened.json()["snapshot"]
    read = service.post("/browser/snapshot", json=ASKER)
    assert read.status_code == 200, read.text
    assert "Standard: $14 per seat each month" in read.json()["snapshot"]


def test_tab_traffic_tracks_sessions_per_target_and_ignores_non_settling_resources() -> None:
    traffic = TabTraffic()
    fallback = {"s0": "t1"}.get

    assert traffic.traffic(None) is None
    idle = traffic.traffic("t1")
    assert idle is not None and idle.fresh == 0 and not idle.opening

    for session_id, target_id in (("s1", "t1"), ("s2", "t1"), ("s3", "t2")):
        traffic.observe(
            "Target.attachedToTarget",
            {"sessionId": session_id, "targetInfo": {"targetId": target_id, "type": "page"}},
            None,
            fallback,
        )

    for ignored in ("Image", "Font", "WebSocket", "EventSource", "Media", "Ping", "Prefetch"):
        traffic.observe(
            "Network.requestWillBeSent",
            {"requestId": f"ign-{ignored}", "type": ignored, "frameId": "t1"},
            "s1",
            fallback,
        )
    after_ignored = traffic.traffic("t1")
    assert after_ignored is not None and after_ignored.fresh == 0 and not after_ignored.opening

    for session_id in ("s1", "s2"):
        traffic.observe(
            "Network.requestWillBeSent",
            {"requestId": "req-1", "type": "Fetch", "frameId": "t1"},
            session_id,
            fallback,
        )
    t1, t2 = traffic.traffic("t1"), traffic.traffic("t2")
    assert t1 is not None and t1.fresh == 2 and not t1.opening
    assert t2 is not None and t2.fresh == 0 and not t2.opening

    traffic.observe("Network.loadingFinished", {"requestId": "req-1"}, "s1", fallback)
    t1 = traffic.traffic("t1")
    assert t1 is not None and t1.fresh == 1

    traffic.observe("Network.loadingFailed", {"requestId": "req-1"}, "s2", fallback)
    t1 = traffic.traffic("t1")
    assert t1 is not None and t1.fresh == 0


def test_tab_traffic_clears_open_requests_on_session_detach_and_clear() -> None:
    traffic = TabTraffic()
    fallback = {"s0": "t1"}.get

    for session_id, target_id in (("s1", "t1"), ("s2", "t1"), ("s3", "t2")):
        traffic.observe(
            "Target.attachedToTarget",
            {"sessionId": session_id, "targetInfo": {"targetId": target_id, "type": "page"}},
            None,
            fallback,
        )

    traffic.observe(
        "Network.requestWillBeSent",
        {"requestId": "subdoc", "type": "Document", "frameId": "subframe-1"},
        "s0",
        fallback,
    )
    t1 = traffic.traffic("t1")
    assert t1 is not None and t1.fresh == 1 and not t1.opening

    traffic.observe(
        "Network.requestWillBeSent",
        {"requestId": "topdoc", "type": "Document", "frameId": "t1"},
        "s1",
        fallback,
    )
    t1 = traffic.traffic("t1")
    assert t1 is not None and t1.fresh == 2 and t1.opening

    traffic.observe("Target.detachedFromTarget", {"sessionId": "s1"}, None, fallback)
    t1 = traffic.traffic("t1")
    assert t1 is not None and t1.fresh == 1 and not t1.opening

    traffic.observe("Target.detachedFromTarget", {"sessionId": "s0"}, None, fallback)
    t1 = traffic.traffic("t1")
    assert t1 is not None and t1.fresh == 0 and not t1.opening

    traffic.observe(
        "Network.requestWillBeSent",
        {"requestId": "t2-req", "type": "XHR", "frameId": "t2"},
        "s3",
        fallback,
    )
    traffic.observe("Target.detachedFromTarget", {"sessionId": "s3"}, None, fallback)
    t2 = traffic.traffic("t2")
    assert t2 is not None and t2.fresh == 0 and not t2.opening

    traffic.observe(
        "Network.requestWillBeSent",
        {"requestId": "cleared", "type": "Fetch", "frameId": "t1"},
        "s2",
        fallback,
    )
    traffic.clear()
    cleared = traffic.traffic("t1")
    assert cleared is not None and cleared.fresh == 0 and not cleared.opening


def test_tab_traffic_fences_epoch_and_allowed_and_handles_empty_detach_target() -> None:
    traffic = TabTraffic()
    epoch = 1
    allowed = True
    traffic.bind(lambda: epoch, lambda: allowed)
    fallback = {"s0": "t1"}.get

    traffic.observe(
        "Network.requestWillBeSent",
        {"requestId": "r1", "type": "Document", "frameId": "t1"},
        "s0",
        fallback,
    )
    active = traffic.traffic("t1")
    assert active is not None and active.fresh == 1 and active.opening

    traffic.observe(
        "Target.detachedFromTarget", {"sessionId": "s0", "targetId": ""}, None, fallback
    )
    after_empty_target_detach = traffic.traffic("t1")
    assert (
        after_empty_target_detach is not None
        and after_empty_target_detach.fresh == 0
        and not after_empty_target_detach.opening
    )

    traffic.observe(
        "Network.requestWillBeSent",
        {"requestId": "r2", "type": "Fetch", "frameId": "t1"},
        "s0",
        fallback,
    )
    allowed = False
    assert traffic.traffic("t1") is None
    allowed = True
    after_reallow = traffic.traffic("t1")
    assert after_reallow is not None and after_reallow.fresh == 0

    traffic.observe(
        "Network.requestWillBeSent",
        {"requestId": "r3", "type": "Fetch", "frameId": "t1"},
        "s0",
        fallback,
    )
    epoch = 2
    after_epoch = traffic.traffic("t1")
    assert after_epoch is not None and after_epoch.fresh == 0
