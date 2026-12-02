"""Long commands are admitted through the service's public bounded execution API."""

from fastapi.testclient import TestClient


def test_managed_command_admits_more_than_ten_minutes(service: TestClient) -> None:
    response = service.post(
        "/terminal/start",
        json={
            "session_id": "long-build",
            "trigger": "chat",
            "task_id": "build-task",
            "command_id": "long-build",
            "command": "printf ready",
            "timeout": 900,
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["command_id"] == "long-build"


def test_managed_command_refuses_more_than_one_hour(service: TestClient) -> None:
    response = service.post(
        "/terminal/start",
        json={
            "session_id": "too-long",
            "trigger": "chat",
            "task_id": "too-long-task",
            "command_id": "too-long",
            "command": "printf forbidden",
            "timeout": 3601,
        },
    )
    assert response.status_code == 422
