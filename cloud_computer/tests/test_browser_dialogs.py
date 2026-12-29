"""Website confirmations wait for checked scope without replaying their triggering action."""

import asyncio
import contextlib
import http.server
import logging
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from cdp_use import CDPClient
from fastapi.testclient import TestClient

from cloud_computer import modal_privacy
from tests.conftest import ASKER, PAGES, service_on
from tests.test_working_a_page import open_page, ref_of


@pytest.fixture
def service(data_dir: Path) -> Iterator[TestClient]:
    with service_on(data_dir, give_up_after=25) as client:
        yield client


@pytest.fixture
def dismiss_from_screen(monkeypatch: pytest.MonkeyPatch) -> Callable[[TestClient], None]:
    send = CDPClient.send_raw
    clicked_target: tuple[CDPClient, str | None] | None = None

    async def observe_protocol(
        client: CDPClient, method: str, params: Any = None, session_id: str | None = None
    ) -> dict[str, Any]:
        nonlocal clicked_target
        if method == "Input.dispatchMouseEvent" and params.get("type") == "mouseReleased":
            clicked_target = (client, session_id)
        return await send(client, method, params, session_id)

    monkeypatch.setattr(CDPClient, "send_raw", observe_protocol)

    def dismiss(service: TestClient) -> None:
        async def cancel() -> None:
            assert clicked_target is not None
            client, session_id = clicked_target
            async with asyncio.timeout(2):
                await send(client, "Page.handleJavaScriptDialog", {"accept": False}, session_id)

        assert service.portal is not None
        service.portal.call(cancel)

    return dismiss


def test_confirmation_is_observed_before_its_effect_and_accepts_only_checked_scope(
    service: TestClient, pages: str
) -> None:
    opened = open_page(service, f"{pages}/dialogs.html")
    clicked = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(opened, "button", "Save record")}
    )
    assert clicked.status_code == 200, clicked.text
    result = clicked.json()
    assert "Saved exactly once" not in result["snapshot"]
    pending = result["dialog"]
    assert pending["state"] == "pending" and pending["kind"] == "confirm"
    assert pending["message"] == "Save this requested record?"
    identity = {**ASKER, "dialog_id": pending["id"]}
    unchecked = service.post("/browser/dialog", json={**identity, "accept": True})
    assert unchecked.status_code != 200
    evidence = service.post("/browser/dialog-evidence", json=identity)
    assert evidence.status_code == 200, evidence.text
    accepted = service.post(
        "/browser/dialog",
        json={**identity, "accept": True, "expected_evidence": evidence.json()["digest"]},
    )
    assert accepted.status_code == 200, accepted.text
    assert "Saved exactly once" in accepted.json()["snapshot"]
    assert accepted.json()["dialog"]["state"] == "accepted"
    assert (
        service.post(
            "/browser/dialog",
            json={**identity, "accept": True, "expected_evidence": evidence.json()["digest"]},
        ).status_code
        != 200
    )


def test_cancelling_a_new_decision_preserves_other_work(service: TestClient, pages: str) -> None:
    opened = open_page(service, f"{pages}/dialogs.html")
    clicked = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(opened, "button", "Unexpected discard")}
    )
    assert clicked.status_code == 200, clicked.text
    identity = {**ASKER, "dialog_id": clicked.json()["dialog"]["id"]}
    blocked = service.post("/browser/navigate", json={**ASKER, "url": f"{pages}/next.html"})
    assert blocked.status_code != 200
    evidence = service.post("/browser/dialog-evidence", json=identity)
    cancelled = service.post(
        "/browser/dialog",
        json={**identity, "accept": False, "expected_evidence": evidence.json()["digest"]},
    )
    assert cancelled.status_code == 200, cancelled.text
    assert "Record unchanged" in cancelled.json()["snapshot"]
    assert "Other work discarded" not in cancelled.json()["snapshot"]
    assert cancelled.json()["dialog"]["state"] == "cancelled"


@pytest.mark.parametrize(
    ("button", "kind", "state", "message", "result"),
    [
        (
            "Show validation",
            "alert",
            "accepted",
            "Validation failed: choose a region",
            "Record unchanged",
        ),
        ("Unsupported prompt", "prompt", "cancelled", "Enter another value", "Prompt cancelled"),
    ],
)
def test_alert_and_unsupported_prompt_report_the_outcome_without_the_prompt_default(
    service: TestClient, pages: str, button: str, kind: str, state: str, message: str, result: str
) -> None:
    opened = open_page(service, f"{pages}/dialogs.html")
    clicked = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(opened, "button", button)}
    )
    assert clicked.status_code == 200, clicked.text
    outcome = clicked.json()
    assert outcome["dialog"]["kind"] == kind and outcome["dialog"]["state"] == state
    assert outcome["dialog"]["message"] == message
    assert result in outcome["snapshot"]
    assert "private default" not in clicked.text


@pytest.mark.parametrize("accept", [False, True])
def test_before_unload_requires_a_checked_decision_and_reports_the_result(
    service: TestClient, pages: str, accept: bool
) -> None:
    opened = open_page(service, f"{pages}/dialogs.html")
    edited = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(opened, "button", "Edit unsaved record")}
    )
    assert edited.status_code == 200, edited.text
    leaving = service.post("/browser/navigate", json={**ASKER, "url": f"{pages}/next.html"})
    assert leaving.status_code == 200, leaving.text
    assert leaving.json()["dialog"]["kind"] == "beforeunload"
    identity = {**ASKER, "dialog_id": leaving.json()["dialog"]["id"]}
    evidence = service.post("/browser/dialog-evidence", json=identity)
    staying = service.post(
        "/browser/dialog",
        json={**identity, "accept": accept, "expected_evidence": evidence.json()["digest"]},
    )
    assert staying.status_code == 200, staying.text
    if accept:
        assert staying.json()["url"] == f"{pages}/next.html"
        assert staying.json()["dialog"]["state"] == "accepted"
    else:
        assert staying.json()["url"] == f"{pages}/dialogs.html"
        assert "Unsaved record preserved" in staying.json()["snapshot"]


def test_dialog_authority_does_not_outlive_its_original_action_deadline(
    data_dir: Path,
    pages: str,
    monkeypatch: pytest.MonkeyPatch,
    dismiss_from_screen: Callable[[TestClient], None],
) -> None:
    from types import SimpleNamespace

    from cloud_computer import browser_dialogs, browser_operations

    budget = 25.0
    with service_on(data_dir, give_up_after=budget) as service:
        opened = open_page(service, f"{pages}/dialogs.html")
        clock = [time.monotonic()]
        original_clock = clock[0]
        controlled = SimpleNamespace(monotonic=lambda: clock[0])
        monkeypatch.setattr(browser_operations, "time", controlled)
        monkeypatch.setattr(browser_dialogs, "time", controlled)
        clicked = service.post(
            "/browser/click", json={**ASKER, "ref": ref_of(opened, "button", "Save record")}
        )
        assert clicked.status_code == 200, clicked.text
        identity = {**ASKER, "dialog_id": clicked.json()["dialog"]["id"]}
        clock[0] = original_clock + budget / 2
        evidence = service.post("/browser/dialog-evidence", json=identity)
        assert evidence.status_code == 200, evidence.text
        original = CDPClient.send_raw
        handled = 0

        async def observe_response(
            client: CDPClient, method: str, params: Any = None, session_id: str | None = None
        ) -> dict[str, Any]:
            nonlocal handled
            if method == "Page.handleJavaScriptDialog":
                handled += 1
            return await original(client, method, params, session_id)

        monkeypatch.setattr(CDPClient, "send_raw", observe_response)
        clock[0] = original_clock + budget + 1
        refused = service.post(
            "/browser/dialog",
            json={**identity, "accept": True, "expected_evidence": evidence.json()["digest"]},
        )
        assert refused.status_code == 409, refused.text
        assert "expired" in refused.json()["error"]
        assert handled == 0
        dismiss_from_screen(service)


def test_human_dismissal_during_take_over_allows_a_fresh_read_after_hand_back(
    service: TestClient, pages: str, dismiss_from_screen: Callable[[TestClient], None]
) -> None:
    opened = open_page(service, f"{pages}/dialogs.html")
    clicked = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(opened, "button", "Save record")}
    )
    assert clicked.status_code == 200, clicked.text
    identity = {**ASKER, "dialog_id": clicked.json()["dialog"]["id"]}
    evidence = service.post("/browser/dialog-evidence", json=identity)
    assert service.post("/screen/take-over").status_code == 200
    assert (
        service.post(
            "/browser/dialog",
            json={**identity, "accept": True, "expected_evidence": evidence.json()["digest"]},
        ).status_code
        == 409
    )

    dismiss_from_screen(service)
    returned = service.post("/screen/hand-back")
    assert returned.status_code == 200, returned.text
    read = service.post("/browser/snapshot", json=ASKER)
    assert read.status_code == 200, read.text
    assert "Record unchanged" in read.json()["snapshot"]
    assert "Saved exactly once" not in read.json()["snapshot"]
    assert service.post("/browser/dialog-evidence", json=identity).status_code == 409


def test_dialog_text_cannot_leak_a_credential_field_created_by_the_triggering_click(
    service: TestClient,
    pages: str,
    caplog: pytest.LogCaptureFixture,
    dismiss_from_screen: Callable[[TestClient], None],
) -> None:
    opened = open_page(service, f"{pages}/dialogs.html")
    caplog.set_level(logging.DEBUG)
    caplog.set_level(logging.DEBUG, logger="websockets.client")
    caplog.set_level(logging.DEBUG, logger="cdp_use.client")
    clicked = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(opened, "button", "Reveal private value")}
    )
    assert "dialog-private-value-729" not in clicked.text
    assert "private" in clicked.text.lower() or "credential" in clicked.text.lower()
    assert all("dialog-private-value-729" not in record.getMessage() for record in caplog.records)
    dialog = clicked.json().get("dialog")
    if dialog and dialog["state"] == "pending":
        dismiss_from_screen(service)


@pytest.mark.parametrize("change", ["stop", "supersede"])
def test_a_pending_dialog_cannot_cross_a_stopped_or_new_execution(
    service: TestClient, pages: str, change: str, dismiss_from_screen: Callable[[TestClient], None]
) -> None:
    owner = {**ASKER, "task_id": "dialog-owner", "epoch": 1}
    assert service.post("/tasks/claim", json=owner).status_code == 200
    opened = service.post("/browser/navigate", json={**owner, "url": f"{pages}/dialogs.html"})
    assert opened.status_code == 200, opened.text
    clicked = service.post(
        "/browser/click", json={**owner, "ref": ref_of(opened.json(), "button", "Save record")}
    )
    assert clicked.status_code == 200, clicked.text
    identity = {**owner, "dialog_id": clicked.json()["dialog"]["id"]}
    evidence = service.post("/browser/dialog-evidence", json=identity)
    replacement = {**owner, "epoch": 2}
    if change == "stop":
        assert service.post("/tasks/stop", json=owner).status_code == 200
    else:
        assert service.post("/tasks/claim", json=replacement).status_code == 200
    rejected = service.post(
        "/browser/dialog",
        json={**identity, "accept": True, "expected_evidence": evidence.json()["digest"]},
    )
    assert rejected.status_code == 409, rejected.text
    if change == "stop":
        assert service.post("/tasks/claim", json=replacement).status_code == 200
    assert (
        service.post("/browser/dialog-evidence", json={**identity, "epoch": 2}).status_code == 409
    )
    dismiss_from_screen(service)


def test_a_confirmed_save_can_report_its_following_alert_without_another_input(
    service: TestClient, pages: str
) -> None:
    opened = open_page(service, f"{pages}/dialogs.html")
    clicked = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(opened, "button", "Save with alert")}
    )
    assert clicked.status_code == 200, clicked.text
    identity = {**ASKER, "dialog_id": clicked.json()["dialog"]["id"]}
    evidence = service.post("/browser/dialog-evidence", json=identity)
    saved = service.post(
        "/browser/dialog",
        json={**identity, "accept": True, "expected_evidence": evidence.json()["digest"]},
    )
    assert saved.status_code == 200, saved.text
    assert "Save followed by useful alert" in saved.json()["snapshot"]
    assert saved.json()["dialog"]["kind"] == "alert"
    assert saved.json()["dialog"]["message"] == "Record saved with validation note"
    assert saved.json()["dialog"]["state"] == "accepted"


def test_an_uncertain_dialog_response_is_not_retried_or_treated_as_a_crashed_tab(
    service: TestClient,
    pages: str,
    monkeypatch: pytest.MonkeyPatch,
    dismiss_from_screen: Callable[[TestClient], None],
) -> None:
    opened = open_page(service, f"{pages}/dialogs.html")
    clicked = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(opened, "button", "Save record")}
    )
    assert clicked.status_code == 200, clicked.text
    identity = {**ASKER, "dialog_id": clicked.json()["dialog"]["id"]}
    evidence = service.post("/browser/dialog-evidence", json=identity)
    send = CDPClient.send_raw
    attempts = 0

    async def uncertain_response(
        client: CDPClient, method: str, params: Any = None, session_id: str | None = None
    ) -> dict[str, Any]:
        nonlocal attempts
        if method == "Page.handleJavaScriptDialog":
            attempts += 1
            raise ConnectionError("Controlled lost dialog dispatch")
        return await send(client, method, params, session_id)

    monkeypatch.setattr(CDPClient, "send_raw", uncertain_response)
    response = service.post(
        "/browser/dialog",
        json={**identity, "accept": True, "expected_evidence": evidence.json()["digest"]},
    )
    assert response.status_code == 504, response.text
    observed = service.post("/browser/snapshot", json=ASKER)
    assert observed.status_code == 200, observed.text
    assert observed.json()["dialog"]["state"] == "unknown"
    regional = service.post("/browser/regions", json=ASKER)
    assert regional.status_code == 400 and "dialog" in regional.text.lower()
    assert not observed.json()["snapshot"]
    assert "opened" not in (observed.json()["notice"] or "")
    assert (
        service.post(
            "/browser/dialog",
            json={**identity, "accept": True, "expected_evidence": evidence.json()["digest"]},
        ).status_code
        == 409
    )
    assert attempts == 1
    dismiss_from_screen(service)


@pytest.mark.parametrize(
    ("button", "secret"),
    [
        ("Coerce private confirmation", "dialog-coercion-private-729"),
        ("Coerce prompt default", "dialog-default-private-729"),
    ],
)
def test_native_dialog_argument_coercion_cannot_bypass_the_private_field_audit(
    service: TestClient,
    pages: str,
    caplog: pytest.LogCaptureFixture,
    button: str,
    secret: str,
    dismiss_from_screen: Callable[[TestClient], None],
) -> None:
    opened = open_page(service, f"{pages}/dialogs.html")
    caplog.set_level(logging.DEBUG)
    clicked = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(opened, "button", button)}
    )
    assert clicked.status_code == 200, clicked.text
    assert secret not in clicked.text
    assert "withheld" in clicked.json()["dialog"]["message"]
    assert all(secret not in record.getMessage() for record in caplog.records)
    if clicked.json()["dialog"]["state"] == "pending":
        dismiss_from_screen(service)


@pytest.fixture
def arriving() -> Iterator[Callable[[float], str]]:
    """The address of the confirmed destination, its body coming some seconds after its title."""
    title, body = (PAGES / "dialog-destination.html").read_bytes().split(b"<script>")
    over = threading.Event()

    class InTwoParts(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(title)
            over.wait(float(self.path.removeprefix("/")))
            with contextlib.suppress(ConnectionError):
                self.wfile.write(b"<script>" + body)

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), InTwoParts)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield lambda seconds: f"http://127.0.0.1:{server.server_address[1]}/{seconds}"
    over.set()
    server.shutdown()
    server.server_close()


def leave_for(service: TestClient, pages: str, destination: str) -> Any:
    """Open `destination` from a page that asks before it is left, and accept."""
    opened = open_page(service, f"{pages}/dialogs.html")
    edit = {**ASKER, "ref": ref_of(opened, "button", "Edit unsaved record")}
    assert service.post("/browser/click", json=edit).status_code == 200
    leaving = service.post("/browser/navigate", json={**ASKER, "url": destination})
    assert leaving.status_code == 200, leaving.text
    identity = {**ASKER, "dialog_id": leaving.json()["dialog"]["id"]}
    evidence = service.post("/browser/dialog-evidence", json=identity)
    return service.post(
        "/browser/dialog",
        json={**identity, "accept": True, "expected_evidence": evidence.json()["digest"]},
    )


def test_an_alert_on_the_confirmed_destination_retains_navigation_readiness(
    service: TestClient, pages: str
) -> None:
    destination = f"{pages}/dialog-destination.html"
    arrived = leave_for(service, pages, destination)
    assert arrived.status_code == 200, arrived.text
    assert arrived.json()["url"] == destination
    assert "Destination workflow ready" in arrived.json()["snapshot"]
    assert arrived.json()["dialog"]["kind"] == "alert"
    assert arrived.json()["dialog"]["state"] == "accepted"


def test_an_alert_on_a_destination_still_arriving_is_answered(
    service: TestClient, pages: str, arriving: Callable[[float], str]
) -> None:
    arrived = leave_for(service, pages, arriving(0.5))
    assert arrived.status_code == 200, arrived.text
    assert "Destination workflow ready" in arrived.json()["snapshot"]
    assert arrived.json()["dialog"]["kind"] == "alert"
    assert arrived.json()["dialog"]["state"] == "accepted"


def test_a_destination_that_never_finishes_arriving_is_said_to_be_loading(
    data_dir: Path,
    pages: str,
    arriving: Callable[[float], str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(modal_privacy, "_ARRIVING_SECONDS", 0.2)
    with service_on(data_dir, give_up_after=8) as service:
        arrived = leave_for(service, pages, arriving(60))
    assert arrived.status_code == 409, arrived.text
    assert "still loading" in arrived.json()["error"]
