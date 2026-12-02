"""Atlas reads the page in front: navigate opens it, snapshot reads it again."""

import socket

from fastapi.testclient import TestClient

from tests import page_view
from tests.conftest import ASKER


def test_navigate_answers_the_pages_address_title_and_numbered_elements(
    service: TestClient, pages: str
) -> None:
    response = service.post("/browser/navigate", json={"url": f"{pages}/pricing.html", **ASKER})

    assert response.status_code == 200
    page = response.json()
    assert page["url"] == f"{pages}/pricing.html"
    assert page["title"] == "Acme pricing"
    assert "$40 per seat each month" in page["snapshot"]
    assert page_view.line_of(page["snapshot"], "button", "Request a demo")
    assert page_view.line_of(page["snapshot"], "link", "Talk to sales")


def test_snapshot_reads_the_page_in_front_again(service: TestClient, pages: str) -> None:
    service.post("/browser/navigate", json={"url": f"{pages}/pricing.html", **ASKER})

    page = service.post("/browser/snapshot", json=ASKER).json()

    assert page["title"] == "Acme pricing"
    assert "Request a demo" in page["snapshot"]


def test_a_snapshot_never_holds_what_is_typed_into_a_password_field(
    service: TestClient, pages: str
) -> None:
    response = service.post("/browser/navigate", json={"url": f"{pages}/sign-in.html", **ASKER})
    assert response.status_code == 409
    assert "snapshot" not in response.json()
    assert "hunter2-secret" not in response.text
    assert service.post("/browser/picture", json=ASKER).status_code == 409


def test_a_page_that_cant_be_opened_is_a_plain_error_naming_it_and_chromes_reason(
    service: TestClient,
) -> None:
    nobody_listens = f"http://127.0.0.1:{_unused_port()}/"

    response = service.post("/browser/navigate", json={"url": nobody_listens, **ASKER})

    assert response.status_code == 502
    assert response.json() == {
        "error": f"Couldn't open {nobody_listens}: net::ERR_CONNECTION_REFUSED"
    }


def _unused_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def test_public_product_copy_is_not_a_filled_credential_field(
    service: TestClient, pages: str
) -> None:
    response = service.post(
        "/browser/navigate", json={**ASKER, "url": f"{pages}/public-credential-words.html"}
    )
    assert response.status_code == 200, response.text
    assert "Public product facts" in response.json()["snapshot"]


def test_inspectable_public_shadow_widgets_do_not_block_public_research(
    service: TestClient, pages: str
) -> None:
    response = service.post(
        "/browser/navigate", json={**ASKER, "url": f"{pages}/public-closed-shadow.html"}
    )
    assert response.status_code == 200, response.text
    assert "Product research" in response.json()["snapshot"]
    protected = service.post(
        "/browser/navigate", json={**ASKER, "url": f"{pages}/public-closed-shadow.html?filled=1"}
    )
    assert protected.status_code == 409
    assert "private-shadow-value" not in protected.text


def test_a_filled_open_shadow_inside_a_closed_widget_stays_private(
    service: TestClient, pages: str
) -> None:
    response = service.post(
        "/browser/navigate", json={**ASKER, "url": pages + "/public-closed-shadow.html?nested=1"}
    )
    assert response.status_code == 409
    assert "nested-private-value" not in response.text


def test_public_closed_widget_controls_are_readable_but_credential_selectors_remain_private(
    service: TestClient, pages: str
) -> None:
    public = service.post(
        "/browser/navigate",
        json={**ASKER, "url": pages + "/public-closed-shadow.html?public-controls=1"},
    )
    assert public.status_code == 200, public.text
    assert "Product research" in public.json()["snapshot"]
    private = service.post(
        "/browser/navigate",
        json={**ASKER, "url": pages + "/public-closed-shadow.html?private-select=1"},
    )
    assert private.status_code == 409
    assert "private-api-key" not in private.text
