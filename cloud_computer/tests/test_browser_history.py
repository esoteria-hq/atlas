"""History and deliberate refresh return a new guarded page without reusing old controls."""

from fastapi.testclient import TestClient

from tests.conftest import ASKER
from tests.test_working_a_page import open_page, ref_of


def test_forward_and_refresh_observe_the_new_document(service: TestClient, pages: str) -> None:
    open_page(service, f"{pages}/pricing.html")
    form = open_page(service, f"{pages}/form.html")
    old = ref_of(form, "textbox", "Name")
    assert service.post("/browser/back", json=ASKER).status_code == 200
    forward = service.post("/browser/history", json={**ASKER, "action": "forward"})
    assert forward.status_code == 200, forward.text
    assert forward.json()["title"] == "Lead form"
    assert (
        service.post(
            "/browser/type",
            json={
                **ASKER,
                "ref": ref_of(forward.json(), "textbox", "Name"),
                "text": "Unsaved draft",
            },
        ).status_code
        == 200
    )
    refreshed = service.post("/browser/history", json={**ASKER, "action": "refresh"})
    assert refreshed.status_code == 200, refreshed.text
    assert "Unsaved draft" not in refreshed.json()["snapshot"]
    obsolete = service.post("/browser/type", json={**ASKER, "ref": old, "text": "Wrong document"})
    assert obsolete.status_code == 409, obsolete.text
