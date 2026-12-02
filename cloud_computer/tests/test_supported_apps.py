"""Supported graphical app requests fail clearly when no Linux display is available."""

import pytest
from fastapi.testclient import TestClient


@pytest.mark.parametrize("app", ["document", "spreadsheet", "files"])
def test_supported_app_admission_requires_owned_linux_display(
    service: TestClient, app: str
) -> None:
    answer = service.post(
        "/computer/open",
        json={
            "session_id": "office",
            "task_id": "office-task",
            "trigger": "chat",
            "app": app,
        },
    )
    assert answer.status_code == 400
    assert "Linux display" in answer.json()["error"]
