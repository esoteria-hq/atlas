"""Private fill: the service types values the engine holds (a saved password, a code the user
typed) into a page's fields itself and answers only a receipt per field; the values reach no
answer, log line, snapshot, picture or file."""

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


def opened(service: TestClient, url: str) -> Json:
    page = service.post("/browser/navigate", json={**OWNER, "url": url})
    assert page.status_code == 200, page.json()
    return page.json()


def field_ref(page: Json, name: str) -> int:
    return page_view.ref(str(page["snapshot"]), "textbox", name)


def title(service: TestClient) -> str:
    tabs = service.post("/browser/tabs", json={**OWNER, "action": "list"})
    assert tabs.status_code == 200, tabs.json()
    return str(next(tab["title"] for tab in tabs.json()["tabs"] if tab["current"]))


def fill(service: TestClient, origin: str, *fields: Json, submit: bool = False) -> Json:
    response = service.post(
        "/browser/fill-private",
        json={**OWNER, "origin": origin, "fields": list(fields), "submit_after_fill": submit},
    )
    assert response.status_code == 200, response.json()
    assert PASSWORD not in response.text
    return response.json()


def test_a_saved_login_is_typed_by_value_and_the_form_is_left_unsent(
    service: TestClient, pages: str
) -> None:
    page = opened(service, f"{pages}/private-login.html")

    receipt = fill(
        service,
        pages,
        {
            "id": "username",
            "kind": "username",
            "target": {"ref": field_ref(page, "Email")},
            "value": EMAIL,
        },
        {"id": "password", "kind": "password", "target": {"label": "Password"}, "value": PASSWORD},
    )

    assert receipt == {
        "fields": [
            {"id": "username", "status": "filled", "reason": None, "detail": ""},
            {"id": "password", "status": "filled", "reason": None, "detail": ""},
        ],
        "submitted": False,
    }
    assert title(service) == "email right, password right"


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


def protocol_lines(caplog: pytest.LogCaptureFixture) -> int:
    return sum(r.name in ("websockets.client", "cdp_use.client") for r in caplog.records)


def test_a_filled_password_is_in_no_answer_log_line_snapshot_picture_or_file(
    logged: TestClient, pages: str, data_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    service = logged
    opened(service, f"{pages}/private-login.html")
    receipt = fill(
        service,
        pages,
        {"id": "password", "kind": "password", "target": {"label": "Password"}, "value": PASSWORD},
    )
    reads = [
        service.post(path, json=OWNER)
        for path in ("/browser/snapshot", "/browser/picture", "/browser/read")
    ]
    bad = {
        "id": "password",
        "kind": "password",
        "target": {"label": "Password", "ref": 3},
        "value": PASSWORD,
    }
    refused = service.post(
        "/browser/fill-private", json={**OWNER, "origin": pages, "fields": [bad]}
    )
    assert title(service) == "email wrong, password right"
    assert receipt["fields"][0]["status"] == "filled"
    assert [read.status_code for read in reads] == [200, 409, 200]
    assert refused.status_code == 422
    lines = [
        f"{record.name} {record.getMessage()} {record.exc_text or ''}" for record in caplog.records
    ]
    files = [
        path.read_bytes().decode(errors="replace")
        for path in data_dir.rglob("*")
        if path.is_file() and "browser-profile" not in path.parts
    ]
    assert protocol_lines(caplog) > 10, "protocol logging wasn't captured"
    for text in [*(read.text for read in reads), refused.text, *lines, *files]:
        assert PASSWORD not in text, text[:500]


def test_a_later_fill_that_types_nothing_keeps_the_earlier_value_out_of_the_log(
    logged: TestClient, pages: str, caplog: pytest.LogCaptureFixture
) -> None:
    service = logged
    opened(service, f"{pages}/private-login.html")
    fill(
        service,
        pages,
        {"id": "password", "kind": "password", "target": {"label": "Password"}, "value": PASSWORD},
    )
    missing = {"id": "code", "kind": "otp", "target": {"label": "Security code"}, "value": "246810"}
    later = fill(service, pages, missing)
    caplog.clear()

    read = service.post("/browser/read", json=OWNER)

    assert later["fields"][0]["status"] == "missing"
    assert read.status_code == 200, read.text
    assert title(service) == "email wrong, password right"
    assert protocol_lines(caplog) == 0
    assert all(PASSWORD not in record.getMessage() for record in caplog.records)


CODE = "482913"


def test_a_one_field_code_is_submitted_once_it_landed_and_its_page_is_logged_again_once_gone(
    logged: TestClient, pages: str, caplog: pytest.LogCaptureFixture
) -> None:
    service = logged
    opened(service, f"{pages}/private-code.html")

    receipt = fill(
        service,
        pages,
        {"id": "code", "kind": "otp", "target": {"selector": "#code"}, "value": CODE},
        submit=True,
    )
    after = service.post("/browser/snapshot", json=OWNER)
    caplog.clear()
    service.post("/browser/snapshot", json=OWNER)

    assert receipt == {
        "fields": [{"id": "code", "status": "filled", "reason": None, "detail": ""}],
        "submitted": True,
    }
    assert after.status_code == 200, after.json()
    assert "Code accepted" in after.json()["snapshot"]
    assert CODE not in after.text
    assert protocol_lines(caplog) > 0
    assert all(CODE not in record.getMessage() for record in caplog.records)


def test_submit_after_fill_is_refused_for_more_than_one_field(
    service: TestClient, pages: str
) -> None:
    opened(service, f"{pages}/private-login.html")

    refused = service.post(
        "/browser/fill-private",
        json={
            **OWNER,
            "origin": pages,
            "fields": [
                {
                    "id": "username",
                    "kind": "username",
                    "target": {"selector": "#email"},
                    "value": EMAIL,
                },
                {
                    "id": "password",
                    "kind": "password",
                    "target": {"label": "Password"},
                    "value": PASSWORD,
                },
            ],
            "submit_after_fill": True,
        },
    )

    assert refused.status_code == 422
    assert PASSWORD not in refused.text and EMAIL not in refused.text
    assert title(service) == "Sign in to Acme"


def test_fields_atlas_cant_reach_are_refused_with_their_reason(
    service: TestClient, pages: str
) -> None:
    opened(service, f"{pages}/private-unreachable.html")

    receipt = fill(
        service,
        pages,
        {
            "id": "answer",
            "kind": "other_secret",
            "target": {"label": "Security answer"},
            "value": PASSWORD,
        },
        {"id": "pin", "kind": "other_secret", "target": {"label": "PIN"}, "value": "4417"},
        {
            "id": "memorable",
            "kind": "other_secret",
            "target": {"label": "Memorable word"},
            "value": "otter",
        },
        {"id": "nickname", "kind": "plain", "target": {"selector": "#nickname"}, "value": "Dee"},
    )

    assert [(each["id"], each["status"], each["reason"]) for each in receipt["fields"]] == [
        ("answer", "refused", "closed_shadow_root"),
        ("pin", "filled", None),
        ("memorable", "missing", None),
        ("nickname", "filled", None),
    ]
    assert "closed shadow root" in receipt["fields"][0]["detail"]
    assert title(service) == "pin right"


def test_a_cross_origin_iframe_fill_is_admitted_on_reads_and_leaks_no_secret(
    logged: TestClient, pages: str, data_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    service = logged
    secret_pin = "894417"
    opened(service, f"{pages}/private-unreachable.html")

    receipt = fill(
        service,
        pages,
        {"id": "pin", "kind": "other_secret", "target": {"label": "PIN"}, "value": secret_pin},
    )
    reads = [
        service.post(path, json=OWNER)
        for path in ("/browser/snapshot", "/browser/picture", "/browser/read")
    ]

    assert receipt["fields"] == [{"id": "pin", "status": "filled", "reason": None, "detail": ""}]
    assert [read.status_code for read in reads] == [200, 409, 200]
    lines = [
        f"{record.name} {record.getMessage()} {record.exc_text or ''}" for record in caplog.records
    ]
    files = [
        path.read_bytes().decode(errors="replace")
        for path in data_dir.rglob("*")
        if path.is_file() and "browser-profile" not in path.parts
    ]
    for text in [*(read.text for read in reads), *lines, *files]:
        assert secret_pin not in text, text[:500]


def test_a_page_on_another_site_than_the_fill_names_gets_nothing_typed(
    service: TestClient, pages: str
) -> None:
    opened(service, f"{pages}/private-login.html")
    elsewhere = pages.replace("127.0.0.1", "localhost")

    refused = service.post(
        "/browser/fill-private",
        json={
            **OWNER,
            "origin": elsewhere,
            "fields": [
                {
                    "id": "password",
                    "kind": "password",
                    "target": {"label": "Password"},
                    "value": PASSWORD,
                }
            ],
        },
    )

    assert refused.status_code == 409
    assert refused.json()["error"] == (
        f"The page in front is on {pages}, not {elsewhere}, so nothing was typed: open that "
        "site's page first."
    )
    assert title(service) == "Sign in to Acme"


def test_a_code_the_field_wont_take_is_not_submitted_and_the_field_is_left_empty(
    service: TestClient, pages: str
) -> None:
    opened(service, f"{pages}/private-code.html")

    receipt = fill(
        service,
        pages,
        {
            "id": "code",
            "kind": "otp",
            "target": {"label": "Verification code"},
            "value": "4829130077",
        },
        submit=True,
    )
    page = service.post("/browser/snapshot", json=OWNER)

    assert receipt["submitted"] is False
    assert [(each["status"], each["reason"]) for each in receipt["fields"]] == [
        ("refused", "not_taken")
    ]
    assert page.status_code == 200, page.json()
    assert page.json()["title"] == "Enter your code"
    assert "482913" not in page.text


def test_a_code_spread_over_a_box_per_digit_is_taken_out_of_every_box(
    service: TestClient, pages: str
) -> None:
    opened(service, f"{pages}/private-code-boxes.html")

    receipt = fill(
        service,
        pages,
        {"id": "code", "kind": "otp", "target": {"label": "Verification code"}, "value": CODE},
        submit=True,
    )
    page = service.post("/browser/snapshot", json=OWNER)

    assert receipt["submitted"] is False
    assert [(each["status"], each["reason"]) for each in receipt["fields"]] == [
        ("refused", "not_taken")
    ]
    assert title(service) == "No digits"
    assert page.status_code == 200, page.json()


@pytest.mark.parametrize("query", ["", "?advance=1"])
def test_split_one_char_otp_boxes_are_filled_one_digit_per_box_and_submitted(
    service: TestClient, pages: str, query: str
) -> None:
    opened(service, f"{pages}/private-code-split.html{query}")

    receipt = fill(
        service,
        pages,
        {"id": "code", "kind": "otp", "target": {"label": "Verification code"}, "value": CODE},
        submit=True,
    )
    after = service.post("/browser/snapshot", json=OWNER)

    assert receipt == {
        "fields": [{"id": "code", "status": "filled", "reason": None, "detail": ""}],
        "submitted": True,
    }
    assert after.status_code == 200, after.json()
    assert "Code accepted" in after.json()["snapshot"]
    assert CODE not in after.text


def test_split_otp_boxes_that_reject_input_are_undone_and_refused(
    service: TestClient, pages: str
) -> None:
    opened(service, f"{pages}/private-code-split.html?reject=1")

    receipt = fill(
        service,
        pages,
        {"id": "code", "kind": "otp", "target": {"label": "Verification code"}, "value": CODE},
        submit=True,
    )
    page = service.post("/browser/snapshot", json=OWNER)

    assert receipt["submitted"] is False
    assert [(each["status"], each["reason"]) for each in receipt["fields"]] == [
        ("refused", "not_taken")
    ]
    assert title(service) == "Enter your split code"
    assert page.status_code == 200, page.json()
