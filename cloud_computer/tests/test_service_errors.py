"""Only a request the service can't read is answered "Invalid request."; an error inside a
route is the service's own and is never dressed up as the caller's."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cloud_computer.browser import Browser
from tests.conftest import ASKER, KEY, service_on


@pytest.fixture
def service(tmp_path: Path) -> Iterator[TestClient]:
    with service_on(tmp_path) as client:
        yield client


def test_an_unreadable_request_is_invalid(service: TestClient) -> None:
    refused = service.post("/browser/snapshot", content=b"not json")
    assert (refused.status_code, refused.json()) == (422, {"error": "Invalid request."})


def test_an_error_inside_a_route_is_not_called_an_invalid_request(
    tmp_path: Path, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Every /computer/ call answered "Invalid request." for an hour, so Atlas couldn't open
    # the Terminal and nothing said why.
    async def broken(*_: object, **__: object) -> object:
        raise ValueError("a bug in the service")

    monkeypatch.setattr(Browser, "snapshot", broken)
    with service_on(tmp_path) as client:
        client.post("/browser/navigate", json={**ASKER, "url": f"{pages}/pricing.html"})
        answer = TestClient(
            client.app, headers={"Authorization": f"Bearer {KEY}"}, raise_server_exceptions=False
        ).post("/browser/snapshot", json=ASKER)
    assert answer.status_code == 500
    assert "Invalid request." not in answer.text
