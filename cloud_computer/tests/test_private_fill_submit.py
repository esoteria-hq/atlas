"""A login the service typed itself can be submitted: while the only filled protected fields on a
page are ones a private fill typed (recorded by tab and element, never by an attribute the page
could set), the page reads with those values hidden and its own Sign in button can be clicked."""

import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from websockets.frames import Frame

from cloud_computer.app import create_app
from cloud_computer.keys import hash_of
from tests import page_view
from tests.conftest import KEY, local_proxy

type Json = dict[str, Any]

OWNER = {"session_id": "signer", "task_id": "sign-in-to-acme", "trigger": "chat"}
EMAIL = "dana@acme.com"
PASSWORD = "correct-horse-battery-9"


@pytest.fixture
def logged(
    pages: str, data_dir: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    for logger in (None, "websockets.client", "cdp_use.client"):
        caplog.set_level(logging.DEBUG, logger=logger)
    monkeypatch.setattr(Frame, "MAX_LOG_SIZE", 1_000_000)
    app = create_app(
        data_dir=data_dir,
        key_hash=hash_of(KEY),
        headless=True,
        give_up_after=20,
        browser_proxy=local_proxy(),
    )
    with TestClient(app, headers={"Authorization": f"Bearer {KEY}"}) as service:
        yield service


def opened(service: TestClient, url: str) -> Json:
    page = service.post("/browser/navigate", json={**OWNER, "url": url})
    assert page.status_code == 200, page.json()
    return page.json()


def ref(page: Json, role: str, name: str) -> int:
    return page_view.ref(str(page["snapshot"]), role, name)


def fill_login(service: TestClient, pages: str, page: Json) -> Json:
    response = service.post(
        "/browser/fill-private",
        json={
            **OWNER,
            "origin": pages,
            "fields": [
                {
                    "id": "username",
                    "kind": "username",
                    "target": {"ref": ref(page, "textbox", "Email")},
                    "value": EMAIL,
                },
                {
                    "id": "password",
                    "kind": "password",
                    "target": {"label": "Password"},
                    "value": PASSWORD,
                },
            ],
        },
    )
    assert response.status_code == 200, response.json()
    assert [each["status"] for each in response.json()["fields"]] == ["filled", "filled"]
    return response.json()


def click(service: TestClient, button: int) -> tuple[Any, Any]:
    evidence = service.post("/browser/evidence", json={**OWNER, "ref": button})
    if evidence.status_code != 200:
        return evidence, evidence
    digest = evidence.json()["digest"]
    clicked = service.post(
        "/browser/click", json={**OWNER, "ref": button, "expected_evidence": digest}
    )
    return evidence, clicked


def test_a_login_the_service_typed_is_read_hidden_and_signed_in_with_the_pages_own_button(
    logged: TestClient, pages: str, data_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    service = logged
    page = opened(service, f"{pages}/vault-login.html")
    sign_in = ref(page, "button", "Sign in")

    fill_login(service, pages, page)
    snapshot = service.post("/browser/snapshot", json=OWNER)
    text = service.post("/browser/read", json=OWNER)
    found = service.post("/browser/search", json={**OWNER, "pattern": "acme"})
    picture = service.post("/browser/picture", json=OWNER)
    evidence, clicked = click(service, sign_in)
    after = service.post("/browser/picture", json=OWNER)

    assert snapshot.status_code == 200, snapshot.json()
    assert "Sign in to Acme" in snapshot.json()["snapshot"]
    assert text.status_code == 200, text.json()
    assert found.status_code == 200, found.json()
    assert picture.status_code == 409
    assert evidence.status_code == 200, evidence.json()
    assert clicked.status_code == 200, clicked.json()
    assert clicked.json()["title"] == "Acme dashboard"
    assert "Welcome back, Dana" in clicked.json()["snapshot"]
    assert after.status_code == 200, after.json()
    lines = [
        f"{record.name} {record.getMessage()} {record.exc_text or ''}" for record in caplog.records
    ]
    files = [
        path.read_bytes().decode(errors="replace")
        for path in data_dir.rglob("*")
        if path.is_file() and "browser-profile" not in path.parts
    ]
    answers = [snapshot, text, found, picture, evidence, clicked]
    for seen in [*(answer.text for answer in answers), *lines, *files]:
        assert PASSWORD not in seen, seen[:500]
    for answer in answers:
        assert EMAIL not in answer.text, answer.text[:500]


def test_a_value_the_page_copied_into_a_field_atlas_never_typed_in_keeps_the_page_closed(
    service: TestClient, pages: str
) -> None:
    page = opened(service, f"{pages}/vault-login-copy.html")
    sign_in = ref(page, "button", "Sign in")

    fill_login(service, pages, page)
    snapshot = service.post("/browser/snapshot", json=OWNER)
    _, clicked = click(service, sign_in)

    assert snapshot.status_code == 409
    assert clicked.status_code == 409
    assert PASSWORD not in snapshot.text and PASSWORD not in clicked.text


def test_typing_into_a_field_the_service_filled_is_still_refused(
    service: TestClient, pages: str
) -> None:
    page = opened(service, f"{pages}/vault-login.html")

    fill_login(service, pages, page)
    typed = service.post(
        "/browser/type", json={**OWNER, "ref": ref(page, "textbox", "Password"), "text": "guess"}
    )

    assert typed.status_code == 409
    assert "Take over" in typed.json()["error"]


def test_a_password_a_get_form_carried_into_the_next_address_stays_hidden_until_the_page_goes(
    logged: TestClient, pages: str, caplog: pytest.LogCaptureFixture
) -> None:
    service = logged
    page = opened(service, f"{pages}/private-get-login.html")
    sign_in = ref(page, "button", "Sign in")
    fill_login(service, pages, page)

    _, clicked = click(service, sign_in)
    snapshot = service.post("/browser/snapshot", json=OWNER)
    picture = service.post("/browser/picture", json=OWNER)
    caplog.clear()
    elsewhere = opened(service, f"{pages}/private-get-landed.html")
    cleared = service.post("/browser/picture", json=OWNER)

    assert clicked.status_code == 200, clicked.json()
    assert clicked.json()["title"] == "Acme dashboard"
    assert snapshot.status_code == 200, snapshot.json()
    assert "password=[hidden]" in snapshot.json()["url"]
    assert picture.status_code == 409
    assert "may still show a secret" in picture.json()["error"]
    assert "password=" not in elsewhere["url"]
    assert cleared.status_code == 200, cleared.json()
    for answer in (clicked.text, snapshot.text, picture.text):
        assert PASSWORD not in answer, answer[:500]
    assert all(PASSWORD not in record.getMessage() for record in caplog.records)


def test_split_otp_boxes_are_admitted_and_submitted_with_the_pages_button(
    service: TestClient, pages: str
) -> None:
    page = opened(service, f"{pages}/private-code-split.html?advance=1")
    verify = ref(page, "button", "Verify")

    filled = service.post(
        "/browser/fill-private",
        json={
            **OWNER,
            "origin": pages,
            "fields": [
                {
                    "id": "code",
                    "kind": "otp",
                    "target": {"label": "Verification code"},
                    "value": "482913",
                }
            ],
        },
    )
    assert filled.status_code == 200, filled.json()
    assert filled.json()["fields"][0]["status"] == "filled"
    snapshot = service.post("/browser/snapshot", json=OWNER)
    evidence, clicked = click(service, verify)

    assert snapshot.status_code == 200, snapshot.json()
    assert evidence.status_code == 200, evidence.json()
    assert clicked.status_code == 200, clicked.json()
    assert "Code accepted" in clicked.json()["snapshot"]
    assert "482913" not in snapshot.text and "482913" not in clicked.text
