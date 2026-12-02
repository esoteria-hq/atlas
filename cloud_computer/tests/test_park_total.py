"""A parked Pay button carries the words of its page's total line, read from the page as it is
parked, so the user's card can show the total beside the amount the button says; and the button
is clicked only while it and the total still say what the card showed."""

import pytest
from fastapi.testclient import TestClient

from tests.conftest import ASKER, apply_page_change
from tests.page_view import ref

CHANGED = "The page changed after Atlas filled it ({})"


def _parked(service: TestClient, page: str, button: str) -> dict[str, object]:
    opened = service.post("/browser/navigate", json={"url": page, **ASKER}).json()
    send = ref(str(opened["snapshot"]), "button", button)
    response = service.post("/browser/park", json={"ref": send, **ASKER})
    assert response.status_code == 200, response.json()
    return response.json()


def _sent(service: TestClient, parked: dict[str, object]) -> dict[str, object]:
    """The user approves: the run that parked the page has let go of the browser, then it sends."""
    service.post("/browser/release", json=ASKER)
    response = service.post("/parked/send", json={"parked_id": parked["parked_id"], "edits": {}})
    assert response.status_code == 200, response.json()
    return response.json()


def test_a_parked_pay_button_carries_its_pages_total_line(service: TestClient, pages: str) -> None:
    parked = _parked(service, f"{pages}/renewal.html", "Pay $1,200")

    assert parked["button"] == "Pay $1,200"
    assert parked["total"] == "Total due today $1,296.00"


def test_a_page_with_no_total_line_parks_with_none(service: TestClient, pages: str) -> None:
    parked = _parked(service, f"{pages}/inmail.html", "Send")

    assert parked["total"] == ""


@pytest.mark.parametrize(
    ("change", "detail"),
    [
        ("raises", CHANGED.format("the button no longer says what the card shows")),
        ("retotals", CHANGED.format("the total no longer says what the card shows")),
    ],
)
def test_a_pay_button_or_total_that_changed_after_parking_is_never_clicked(
    service_with_pages_behind_running: TestClient,
    pages: str,
    page_signal: str,
    change: str,
    detail: str,
) -> None:
    service = service_with_pages_behind_running
    parked = _parked(service, f"{pages}/renewal.html?{change}&change={page_signal}", "Pay $1,200")
    apply_page_change(pages, page_signal)

    outcome = _sent(service, parked)

    assert outcome == {"outcome": "changed", "detail": detail}


def test_a_pay_button_laid_out_again_saying_the_same_is_clicked(
    service_with_pages_behind_running: TestClient, pages: str, page_signal: str
) -> None:
    service = service_with_pages_behind_running
    parked = _parked(service, f"{pages}/renewal.html?respaces&change={page_signal}", "Pay $1,200")
    apply_page_change(pages, page_signal)

    outcome = _sent(service, parked)

    assert outcome["outcome"] == "sent"
