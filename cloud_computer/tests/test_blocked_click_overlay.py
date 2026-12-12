"""Blocked-click overlay identification: when a modal dialog covers a click target, the refusal
names the obstructing dialog and its visible controls instead of giving a generic covered error."""

from fastapi.testclient import TestClient

from tests.conftest import ASKER
from tests.test_working_a_page import open_page, ref_of


def test_a_click_covered_by_a_modal_dialog_names_the_dialog_and_controls(
    service: TestClient, pages: str
) -> None:
    page = open_page(service, f"{pages}/modal-overlay.html")

    refused = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(page, "button", "Download report")}
    )

    assert refused.status_code == 400, refused.text
    error = str(refused.json()["error"])
    assert error.startswith("Blocked:"), error
    assert "Cookie consent" in error, error
    assert "'Accept'" in error and "'Close'" in error, error

    dismissed = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(page, "button", "Close")}
    )
    assert dismissed.status_code == 200, dismissed.text

    downloaded = service.post(
        "/browser/click",
        json={**ASKER, "ref": ref_of(dismissed.json(), "button", "Download report")},
    )
    assert downloaded.status_code == 200, downloaded.text
    assert "Downloaded" in str(downloaded.json()["snapshot"])
