"""Observed numeric aliases cannot silently become replacement controls or cross tabs."""

from pathlib import Path

from fastapi.testclient import TestClient

from tests.conftest import ASKER, service_on
from tests.test_working_a_page import open_page, ref_of


def test_same_url_replacement_refuses_input_to_the_old_field(
    service: TestClient, pages: str
) -> None:
    page = open_page(service, f"{pages}/reference-identity.html")
    original = ref_of(page, "textbox", "Original")
    changed = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(page, "button", "Replace form")}
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["url"] == page["url"]
    refused = service.post("/browser/type", json={**ASKER, "ref": original, "text": "Unintended"})
    assert refused.status_code == 409, refused.text
    observed = service.post("/browser/snapshot", json=ASKER)
    assert '"Replacement" = "Untouched"' in observed.json()["snapshot"]
    assert "Unintended" not in observed.json()["snapshot"]


def test_a_reference_from_another_tab_cannot_type_into_a_similar_field(
    service: TestClient, pages: str
) -> None:
    page = open_page(service, f"{pages}/reference-identity.html")
    original = ref_of(page, "textbox", "Original")
    opened = service.post("/browser/navigate", json={**ASKER, "url": page["url"], "new_tab": True})
    assert opened.status_code == 200, opened.text
    refused = service.post("/browser/type", json={**ASKER, "ref": original, "text": "Unintended"})
    assert refused.status_code == 409, refused.text
    assert (
        '"Original" = "Unchanged"'
        in service.post("/browser/snapshot", json=ASKER).json()["snapshot"]
    )


def test_harmless_observation_keeps_a_connected_reference_usable(
    service: TestClient, pages: str
) -> None:
    page = open_page(service, f"{pages}/reference-identity.html")
    original = ref_of(page, "textbox", "Original")
    assert service.post("/browser/snapshot", json=ASKER).status_code == 200
    edited = service.post("/browser/type", json={**ASKER, "ref": original, "text": "Intended"})
    assert edited.status_code == 200, edited.text
    assert '"Original" = "Intended"' in edited.json()["snapshot"]


def test_restarting_the_browser_never_reassigns_an_exposed_reference(
    data_dir: Path, pages: str
) -> None:
    with service_on(data_dir) as first:
        old = ref_of(open_page(first, f"{pages}/reference-identity.html"), "textbox", "Original")
    with service_on(data_dir) as second:
        current = open_page(second, f"{pages}/reference-identity.html")
        assert ref_of(current, "textbox", "Original") != old
        refused = second.post("/browser/type", json={**ASKER, "ref": old, "text": "Unintended"})
        assert refused.status_code == 409, refused.text
        assert (
            '"Original" = "Unchanged"'
            in second.post("/browser/snapshot", json=ASKER).json()["snapshot"]
        )
