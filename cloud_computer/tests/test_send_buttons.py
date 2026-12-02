"""Which buttons read as a send: the evidence says so for booking, checkout, subscription and
commitment labels, and a plain click on one is refused, pointing to ProposeElementClick
(docs/adr/2026-10-10-a-browser-send-is-parked-until-the-rep-approves.md)."""

import pytest
from fastapi.testclient import TestClient

from tests.conftest import ASKER
from tests.page_view import ref


def test_evidence_says_whether_clicking_the_target_sends(service: TestClient, pages: str) -> None:
    page = service.post("/browser/navigate", json={"url": f"{pages}/buttons.html", **ASKER}).json()
    snapshot = str(page["snapshot"])

    def sends(named: str) -> object:
        found = ref(snapshot, "button", named)
        evidence = service.post("/browser/evidence", json={"ref": found, **ASKER}).json()
        return evidence["context"]["sends"]

    assert sends("Post") is True
    assert sends("Open the report") is False


def test_evidence_says_booking_checkout_and_subscribe_buttons_send(
    service: TestClient, pages: str
) -> None:
    page = service.post(
        "/browser/navigate", json={"url": f"{pages}/booking-buttons.html", **ASKER}
    ).json()
    snapshot = str(page["snapshot"])

    def sends(label: str) -> object:
        found = ref(snapshot, None, label)
        evidence = service.post("/browser/evidence", json={"ref": found, **ASKER}).json()
        return evidence["context"]["sends"]

    said = {
        label: sends(label)
        for label in (
            "Complete Booking",
            "Reserve",
            "Book now",
            "Book a demo",
            "Request UberX",
            "Request ride",
            "Checkout",
            "Proceed to checkout",
            "Check out",
            "Place order",
            "Subscribe",
            "Start subscription",
            "Start free trial",
            "Confirm booking",
            "Check out our blog",
            "Address book",
            "Pull request",
            "Open the report",
        )
    }

    # A link inviting a read, and nouns that are only spelled like a verb, don't send.
    quiet = {"Check out our blog", "Address book", "Pull request", "Open the report"}
    assert said == {label: label not in quiet for label in said}


def test_evidence_says_cancel_plan_schedule_register_and_paying_continue_buttons_send(
    service: TestClient, pages: str
) -> None:
    page = service.post(
        "/browser/navigate", json={"url": f"{pages}/commitment-buttons.html", **ASKER}
    ).json()
    snapshot = str(page["snapshot"])

    def sends(label: str) -> object:
        found = ref(snapshot, None, label)
        evidence = service.post("/browser/evidence", json={"ref": found, **ASKER}).json()
        return evidence["context"]["sends"]

    said = {
        label: sends(label)
        for label in (
            "Cancel subscription",
            "Cancel membership",
            "Cancel plan",
            "Cancel my Prime membership",
            "Don't cancel my plan",
            "End membership",
            "Turn off auto-renew",
            "Finish cancellation",
            "Cancel items",
            "Cancel order",
            "Unsubscribe",
            "Upgrade",
            "Upgrade to Pro",
            "Downgrade",
            "Change plan",
            "Schedule",
            "Schedule pickup",
            "Schedule a demo",
            "Register",
            "Register for this event",
            "RSVP",
            "Get tickets",
            "Join waitlist",
            "Join the wait list",
            "Notify me",
            "Continue - $42.10",
            "Confirm pickup",
            "Cancel",
            "Continue",
            "Continue to payment",
            "Manage subscription",
            "View schedule",
            "Schedule export",
            "Gift registry",
            "Compare plans",
            "Join meeting",
        )
    }

    # A dialog's Cancel, a step that commits nothing yet (a total shows from the cart onward, so
    # only a step naming its charge is the last) and pages to read don't send.
    quiet = {
        "Cancel",
        "Continue",
        "Continue to payment",
        "Manage subscription",
        "View schedule",
        "Schedule export",
        "Gift registry",
        "Compare plans",
        "Join meeting",
    }
    assert said == {label: label not in quiet for label in said}


def test_a_plain_click_on_cancel_subscription_is_refused(service: TestClient, pages: str) -> None:
    page = service.post(
        "/browser/navigate", json={"url": f"{pages}/commitment-buttons.html", **ASKER}
    ).json()
    found = ref(str(page["snapshot"]), "button", "Cancel subscription")

    response = service.post("/browser/click", json={"ref": found, **ASKER})

    assert response.status_code == 403
    assert "Cancel subscription" in response.json()["error"]
    assert "ProposeElementClick" in response.json()["error"]


@pytest.mark.parametrize(
    "named",
    ["Post", "Pay now", "Connect with Priya", "Submit", "Send message", "Reply all"],
)
def test_a_plain_click_on_a_button_that_reads_like_a_send_is_refused(
    service: TestClient, pages: str, named: str
) -> None:
    page = service.post("/browser/navigate", json={"url": f"{pages}/buttons.html", **ASKER}).json()

    response = service.post(
        "/browser/click", json={"ref": ref(str(page["snapshot"]), "button", named), **ASKER}
    )

    assert response.status_code == 403
    assert named in response.json()["error"]
    assert "ProposeElementClick" in response.json()["error"]
