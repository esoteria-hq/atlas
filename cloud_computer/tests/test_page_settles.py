"""After an action the page is read once it is quiet, with what the action changed."""

import time
from typing import Any

import pytest
from cdp_use import CDPClient
from fastapi.testclient import TestClient

from cloud_computer import browser_diagnostics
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
