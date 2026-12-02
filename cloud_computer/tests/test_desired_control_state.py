"""Desired state operations verify their result and do not blindly toggle controls."""

import pytest
from fastapi.testclient import TestClient

from tests.conftest import ASKER
from tests.test_working_a_page import open_page, ref_of


def test_setting_an_unchecked_state_is_idempotent(service: TestClient, pages: str) -> None:
    page = open_page(service, f"{pages}/desired-state.html")
    body = {**ASKER, "ref": ref_of(page, "checkbox", "Contact permitted"), "checked": False}
    changed = service.post("/browser/click", json=body)
    assert changed.status_code == 200, changed.text
    assert changed.json()["control"]["checked"] is False
    assert changed.json()["control"]["matches"] is True
    assert "Changes: 1" in changed.json()["snapshot"]
    again = service.post("/browser/click", json=body)
    assert again.status_code == 200, again.text
    assert again.json()["control"]["matches"] is True
    assert "Changes: 1" in again.json()["snapshot"]
    assert "Changes: 2" not in again.json()["snapshot"]


def test_an_already_checked_control_is_not_clicked(service: TestClient, pages: str) -> None:
    page = open_page(service, f"{pages}/desired-state.html")
    response = service.post(
        "/browser/click",
        json={**ASKER, "ref": ref_of(page, "checkbox", "Contact permitted"), "checked": True},
    )
    assert response.status_code == 200, response.text
    assert response.json()["control"]["matches"] is True
    assert "Changes: 0" in response.json()["snapshot"]


def test_an_aria_checkbox_reaches_and_reports_the_requested_state(
    service: TestClient, pages: str
) -> None:
    page = open_page(service, f"{pages}/desired-state.html")
    response = service.post(
        "/browser/click",
        json={**ASKER, "ref": ref_of(page, "checkbox", "Include archived"), "checked": True},
    )
    assert response.status_code == 200, response.text
    assert response.json()["control"]["checked"] is True
    assert response.json()["control"]["matches"] is True


def test_radio_unchecking_refuses_without_changing_the_selection(
    service: TestClient, pages: str
) -> None:
    page = open_page(service, f"{pages}/desired-state.html")
    body = {**ASKER, "ref": ref_of(page, "radio", "Primary"), "checked": False}
    refused = service.post("/browser/click", json=body)
    assert refused.status_code == 400, refused.text
    verified = service.post("/browser/click", json={**body, "checked": True})
    assert verified.status_code == 200, verified.text
    assert verified.json()["control"]["checked"] is True


def test_a_mixed_state_refuses_a_blind_toggle(service: TestClient, pages: str) -> None:
    page = open_page(service, f"{pages}/desired-state.html")
    response = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(page, "checkbox", "Mixed"), "checked": True}
    )
    assert response.status_code == 400, response.text
    assert "definite checked state" in response.json()["error"]


def test_multiple_options_set_a_desired_selection_without_toggling(
    service: TestClient, pages: str
) -> None:
    page = open_page(service, f"{pages}/desired-state.html")
    body = {**ASKER, "ref": ref_of(page, "select", "Plans"), "options": ["Monthly", "trial"]}
    changed = service.post("/browser/select", json=body)
    assert changed.status_code == 200, changed.text
    assert changed.json()["control"]["selected"] == ["monthly", "trial"]
    assert changed.json()["control"]["matches"] is True
    again = service.post("/browser/select", json=body)
    assert again.status_code == 200, again.text
    assert "Selection changes: 1" in again.json()["snapshot"]
    assert "Selection changes: 2" not in again.json()["snapshot"]


def test_an_empty_desired_selection_clears_the_control(service: TestClient, pages: str) -> None:
    page = open_page(service, f"{pages}/desired-state.html")
    response = service.post(
        "/browser/select", json={**ASKER, "ref": ref_of(page, "select", "Plans"), "options": []}
    )
    assert response.status_code == 200, response.text
    assert response.json()["control"]["selected"] == []
    assert response.json()["control"]["matches"] is True


def test_unknown_options_refuse_the_entire_change(service: TestClient, pages: str) -> None:
    page = open_page(service, f"{pages}/desired-state.html")
    body = {**ASKER, "ref": ref_of(page, "select", "Plans")}
    refused = service.post("/browser/select", json={**body, "options": ["Monthly", "Missing"]})
    assert refused.status_code == 400, refused.text
    verified = service.post("/browser/select", json={**body, "options": ["Annual"]})
    assert verified.status_code == 200, verified.text
    assert verified.json()["control"]["selected"] == ["yearly"]
    assert "Selection changes: 0" in verified.json()["snapshot"]


def test_duplicate_labels_refuse_an_ambiguous_choice(service: TestClient, pages: str) -> None:
    page = open_page(service, f"{pages}/desired-state.html")
    response = service.post(
        "/browser/select",
        json={**ASKER, "ref": ref_of(page, "select", identity="duplicates"), "options": ["Shared"]},
    )
    assert response.status_code == 400, response.text
    assert "exactly one" in response.json()["error"]


def test_multiple_choices_refuse_a_single_select_control(service: TestClient, pages: str) -> None:
    page = open_page(service, f"{pages}/desired-state.html")
    response = service.post(
        "/browser/select",
        json={**ASKER, "ref": ref_of(page, "select", identity="single"), "options": ["a"]},
    )
    assert response.status_code == 400, response.text
    assert "multiple-select" in response.json()["error"]


@pytest.mark.parametrize("change", ["disabled", "covered"])
def test_a_multiselect_that_becomes_unavailable_refuses_the_whole_change(
    service: TestClient, pages: str, page_signal: str, change: str
) -> None:
    from tests.conftest import apply_page_change

    page = open_page(service, f"{pages}/desired-state.html?{change}&change={page_signal}")
    apply_page_change(pages, page_signal)
    response = service.post(
        "/browser/select",
        json={**ASKER, "ref": ref_of(page, "select", "Plans"), "options": ["monthly"]},
    )
    assert response.status_code == 400, response.text
    observed = service.post("/browser/snapshot", json=ASKER)
    assert "Selection changes: 1" not in observed.json()["snapshot"]
