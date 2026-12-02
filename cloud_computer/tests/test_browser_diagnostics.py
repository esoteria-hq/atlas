"""Authenticated diagnostics describe actual page failures without retaining page values."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.conftest import service_on
from tests.test_browser_pixels import OWNER
from tests.test_working_a_page import ref_of


@pytest.fixture
def service(data_dir: Path) -> Iterator[TestClient]:
    with service_on(data_dir, give_up_after=10) as client:
        yield client


def open_failures(service: TestClient, pages: str) -> dict[str, object]:
    assert service.post("/tasks/claim", json=OWNER).status_code == 200
    opened = service.post(
        "/browser/navigate", json={**OWNER, "url": pages + "/diagnostic-failures.html"}
    )
    assert opened.status_code == 200, opened.text
    return opened.json()


def exercise(service: TestClient, page: dict[str, object], button: str) -> None:
    clicked = service.post("/browser/click", json={**OWNER, "ref": ref_of(page, "button", button)})
    assert clicked.status_code == 200, clicked.text


def test_page_console_and_network_failures_are_bounded_value_free_evidence(
    service: TestClient, pages: str, caplog: pytest.LogCaptureFixture
) -> None:
    opened = open_failures(service, pages)
    exercise(service, opened, "Exercise website failures")
    evidence = service.post("/browser/diagnostics", json=OWNER)
    assert evidence.status_code == 200, evidence.text
    result = evidence.json()
    assert result["available"] is True
    rows = result["entries"]
    assert any(row["kind"] == "http" and row["status"] == 503 for row in rows)
    assert any(row["kind"] == "network" for row in rows)
    assert any(row["kind"] == "console" and row["level"] == "warning" for row in rows)
    assert any(row["kind"] == "exception" and row["error_class"] == "TypeError" for row in rows)
    assert "diagnostic-private-729" not in evidence.text
    assert all("headers" not in row and "url" not in row for row in rows)
    assert "http://" not in evidence.text
    assert all("diagnostic-private-729" not in row.getMessage() for row in caplog.records)
    settled = service.post("/browser/snapshot", json=OWNER)
    assert settled.status_code == 200 and "Website failures exercised" in settled.json()["snapshot"]


def test_a_console_flood_reports_omissions_without_unbounded_retention(
    service: TestClient, pages: str
) -> None:
    opened = open_failures(service, pages)
    exercise(service, opened, "Flood console failures")
    result = service.post("/browser/diagnostics", json=OWNER)
    assert result.status_code == 200, result.text
    data = result.json()
    assert len(data["entries"]) <= 50 and data["omitted"] >= 50
    assert sum(row["count"] for row in data["entries"]) <= 200
    assert len(result.text) < 15000 and "diagnostic-private-729" not in result.text


@pytest.mark.parametrize("boundary", ["stop", "take-over"])
def test_control_or_execution_change_cannot_reuse_prior_diagnostics(
    service: TestClient, pages: str, boundary: str
) -> None:
    opened = open_failures(service, pages)
    exercise(service, opened, "Exercise website failures")
    assert service.post("/browser/diagnostics", json=OWNER).json()["entries"]
    if boundary == "stop":
        assert service.post("/tasks/stop", json=OWNER).status_code == 200
        owner = {**OWNER, "epoch": int(OWNER["epoch"]) + 1}
        assert service.post("/tasks/claim", json=owner).status_code == 200
    else:
        assert (
            service.post("/screen/take-over", json={"task_id": OWNER["task_id"]}).status_code == 200
        )
        assert service.post("/browser/diagnostics", json=OWNER).status_code != 200
        assert (
            service.post("/screen/hand-back", json={"task_id": OWNER["task_id"]}).status_code == 200
        )
        owner = OWNER
    fresh = service.post("/browser/diagnostics", json=owner)
    assert fresh.status_code == 200, fresh.text
    assert fresh.json()["entries"] == []


def test_unavailable_diagnostics_do_not_break_page_work(
    service: TestClient, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from cdp_use import CDPClient

    from cloud_computer import browser_diagnostics

    class Unreachable(CDPClient):
        async def start(self) -> None:
            raise ConnectionError("Controlled diagnostic connection loss")

    monkeypatch.setattr(browser_diagnostics, "CDPClient", Unreachable)
    page = open_failures(service, pages)
    exercise(service, page, "Exercise website failures")
    evidence = service.post("/browser/diagnostics", json=OWNER)
    assert evidence.status_code == 200, evidence.text
    assert evidence.json()["available"] is False and evidence.json()["entries"] == []
    assert "unavailable" in evidence.json()["limitation"].lower()
    snapshot = service.post("/browser/snapshot", json=OWNER)
    assert (
        snapshot.status_code == 200 and "Website failures exercised" in snapshot.json()["snapshot"]
    )


@pytest.mark.parametrize("boundary", ["stop", "take-over", "delete", "shutdown", "disconnect"])
def test_owned_observer_sockets_close_at_lifecycle_boundaries(
    data_dir: Path, pages: str, boundary: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    import time

    from cdp_use import CDPClient

    from cloud_computer import browser_diagnostics

    clients: list[CDPClient] = []

    class Recorded(CDPClient):
        async def start(self) -> None:
            await super().start()
            clients.append(self)

    monkeypatch.setattr(browser_diagnostics, "CDPClient", Recorded)
    with service_on(data_dir, give_up_after=10) as service:
        page = open_failures(service, pages)
        exercise(service, page, "Exercise website failures")
        assert service.post("/browser/diagnostics", json=OWNER).json()["entries"]
        attached = list(clients)
        assert attached and all(client.ws is not None for client in attached)
        if boundary == "disconnect":
            # External transport loss affects this observation socket, not the driver socket.
            assert service.portal is not None
            service.portal.call(attached[-1].stop)
            resumed = service.post("/browser/snapshot", json=OWNER)
            assert resumed.status_code == 200, resumed.text
            diagnostics = service.post("/browser/diagnostics", json=OWNER)
            assert diagnostics.status_code == 200 and diagnostics.json()["available"]
            assert diagnostics.json()["entries"] == []
            assert len(clients) > len(attached)
        elif boundary in {"stop", "delete"}:
            route = "/tasks/stop" if boundary == "stop" else "/tasks/delete"
            answer = service.post(route, json=OWNER)
            assert answer.status_code == 200, answer.text
        elif boundary == "take-over":
            answer = service.post("/screen/take-over", json={"task_id": OWNER["task_id"]})
            assert answer.status_code == 200, answer.text
        if boundary != "shutdown":
            deadline = time.monotonic() + 1
            while any(client.ws is not None for client in attached):
                assert time.monotonic() < deadline, "A fenced diagnostic socket remained open"
                time.sleep(0.02)
    assert all(client.ws is None for client in clients)


@pytest.mark.parametrize(
    "extra", [{"url": "https://example.test"}, {"headers": {}}, {"script": "1"}]
)
def test_diagnostics_refuse_extra_transport_fields_before_task_allocation(
    service: TestClient, extra: dict[str, object]
) -> None:
    response = service.post("/browser/diagnostics", json={**OWNER, **extra})
    assert response.status_code == 422, response.text


def test_oversized_diagnostic_events_limit_observation_without_breaking_the_driver(
    service: TestClient, pages: str
) -> None:
    page = open_failures(service, pages)
    exercise(service, page, "Oversized console failure")
    diagnostic = service.post("/browser/diagnostics", json=OWNER)
    assert diagnostic.status_code == 200, diagnostic.text
    assert diagnostic.json()["available"] is False
    assert "unavailable" in diagnostic.json()["limitation"].lower()
    assert "diagnostic-private-729" not in diagnostic.text
    assert service.post("/browser/snapshot", json=OWNER).status_code == 200


def test_diagnostic_protocol_debug_logs_cannot_expose_console_values(
    service: TestClient,
    pages: str,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import logging

    from cdp_use import CDPClient

    from cloud_computer import browser_diagnostics

    sockets: list[object] = []

    class Recorded(CDPClient):
        async def start(self) -> None:
            await super().start()
            assert self.ws is not None
            sockets.append(self.ws)

    class DiagnosticRecords(logging.Filter):
        def filter(self, record: logging.LogRecord) -> bool:
            return getattr(record, "websocket", None) in sockets

    monkeypatch.setattr(browser_diagnostics, "CDPClient", Recorded)
    caplog.set_level(logging.DEBUG, logger="websockets.client")
    retained = DiagnosticRecords()
    caplog.handler.addFilter(retained)
    try:
        page = open_failures(service, pages)
        exercise(service, page, "Exercise website failures")
        evidence = service.post("/browser/diagnostics", json=OWNER)
        assert evidence.status_code == 200 and evidence.json()["entries"]
        assert sockets
        assert "diagnostic-private-729" not in caplog.text
    finally:
        caplog.handler.removeFilter(retained)


def test_driver_reset_fences_diagnostics_and_preserves_clean_shutdown(tmp_path: Path) -> None:
    import asyncio

    from browser_use.browser.events import NavigateToUrlEvent

    from cloud_computer.browser_diagnostics import Diagnostics
    from cloud_computer.browser_startup import process_event, session_for, stop_for_good
    from cloud_computer.chrome import Chrome

    async def exercise() -> None:
        chrome = Chrome(tmp_path / "profile", headless=True)
        downloads = tmp_path / "downloads"
        downloads.mkdir()
        session = session_for(await chrome.start(), downloads)
        bus = session.event_bus
        diagnostics = Diagnostics(lambda: session, lambda: 1, lambda: True)
        try:
            await session.start()
            await process_event(session, NavigateToUrlEvent(url="about:blank"))
            await diagnostics.bind(session)
            assert diagnostics.status().available
            await session.reset()
            assert not diagnostics.status().available
            await diagnostics.bind(session)
            assert not diagnostics.status().available
            await diagnostics.close()
        finally:
            try:
                await diagnostics.close()
            finally:
                try:
                    await session.stop()
                finally:
                    await chrome.close()
                    await stop_for_good(bus, session.event_bus)

    asyncio.run(exercise())
