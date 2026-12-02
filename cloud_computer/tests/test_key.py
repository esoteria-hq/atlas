"""Only a request carrying the cloud computer's key reaches the browser."""

from fastapi.testclient import TestClient

from tests.conftest import ASKER, KEY


def test_a_request_without_the_cloud_computers_key_is_refused(service: TestClient) -> None:
    anonymous = TestClient(service.app)

    response = anonymous.post("/browser/snapshot", json=ASKER)

    assert response.status_code == 401
    assert response.json() == {"error": "This cloud computer answers only its own profile."}


def test_a_request_with_another_key_is_refused(service: TestClient) -> None:
    impostor = TestClient(service.app, headers={"Authorization": f"Bearer not-{KEY}"})

    response = impostor.post("/browser/snapshot", json=ASKER)

    assert response.status_code == 401
