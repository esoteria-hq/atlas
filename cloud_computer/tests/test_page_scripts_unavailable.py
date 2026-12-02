"""Arbitrary page scripts remain unavailable until they enforce the website approval boundary."""

from fastapi.testclient import TestClient

from tests.conftest import ASKER


def test_the_service_exposes_no_arbitrary_page_script_route(service: TestClient) -> None:
    answer = service.post("/browser/script", json={"script": "async () => 1", **ASKER})

    assert answer.status_code == 404
