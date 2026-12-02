"""Idle shutdown rechecks activity through the cloud computer's authenticated HTTP API."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.conftest import ASKER, service_on


def test_hibernation_without_a_workload_fence_is_refused(service: TestClient) -> None:
    response = service.post(
        "/machine/prepare-sleep",
        json={"idle_for": 0, "mode": "hibernate", "operation_id": "a" * 32},
    )
    assert response.status_code == 409
    assert service.get("/activity").json()["sleeping"] is False


def test_new_browser_work_after_an_idle_check_cancels_sleep(
    service: TestClient, pages: str
) -> None:
    assert service.get("/activity").status_code == 200
    started = service.post("/browser/navigate", json={**ASKER, "url": f"{pages}/pricing.html"})
    assert started.status_code == 200

    preparation = service.post("/machine/prepare-sleep", json={"idle_for": 0})

    assert preparation.status_code == 200
    assert preparation.json() == {"prepared": False}
    assert service.post("/browser/snapshot", json=ASKER).json()["url"] == f"{pages}/pricing.html"


def test_prepared_sleep_rejects_new_work_without_changing_the_page(
    service: TestClient, pages: str
) -> None:
    owner = {**ASKER, "task_id": "sleep-task", "epoch": 1}
    assert service.post("/tasks/claim", json=owner).status_code == 200
    assert (
        service.post(
            "/browser/navigate", json={**owner, "url": f"{pages}/pricing.html"}
        ).status_code
        == 200
    )
    assert service.post("/browser/release", json=owner).status_code == 200
    assert service.post("/machine/prepare-sleep", json={"idle_for": 0}).json() == {"prepared": True}
    assert service.get("/activity").json()["sleeping"] is True
    rejected = service.post("/browser/navigate", json={**owner, "url": f"{pages}/buttons.html"})
    assert rejected.status_code == 503
    assert rejected.headers["Atlas-Machine-State"] == "sleeping"
    rejected_file = service.post(
        "/files/write", json={**owner, "path": "work/never.txt", "content": "not admitted"}
    )
    assert rejected_file.status_code == 503
    assert service.post("/machine/resume").status_code == 200
    assert service.post("/tasks/claim", json=owner).status_code == 200
    page = service.post("/browser/snapshot", json=owner)
    assert page.status_code == 200
    assert page.json()["url"] == f"{pages}/pricing.html"
    assert (
        service.post(
            "/files/info", json={"task_id": owner["task_id"], "epoch": 1, "path": "work/never.txt"}
        ).status_code
        == 404
    )


def test_sleep_preparation_respects_recent_completed_work(service: TestClient, pages: str) -> None:
    service.post("/browser/navigate", json={**ASKER, "url": f"{pages}/pricing.html"})
    service.post("/browser/release", json=ASKER)
    assert service.post("/machine/prepare-sleep", json={"idle_for": 300}).json() == {
        "prepared": False
    }
    assert service.get("/activity").json()["sleeping"] is False


def test_prepared_sleep_and_private_take_over_survive_a_service_restart(
    tmp_path: Path, pages: str
) -> None:
    owner = {**ASKER, "task_id": "protected-sleep", "epoch": 1}
    with service_on(tmp_path) as before:
        before.post("/tasks/claim", json=owner)
        before.post("/browser/navigate", json={**owner, "url": f"{pages}/pricing.html"})
        assert (
            before.post("/screen/take-over", json={"task_id": owner["task_id"]}).status_code == 200
        )
        before.post("/browser/release", json=owner)
        assert (
            before.post("/machine/prepare-sleep", json={"idle_for": 0}).json()["prepared"] is True
        )
    with service_on(tmp_path) as after:
        assert after.get("/activity").json()["sleeping"] is True
        assert after.post("/browser/snapshot", json=owner).status_code == 503
        assert after.post("/machine/resume").status_code == 200
        assert (
            after.get("/screen/control", params={"task_id": owner["task_id"]}).json()["holder"]
            == "rep"
        )
        assert after.post("/browser/snapshot", json=owner).status_code == 409
        assert after.post("/tasks/claim", json=owner).status_code == 200
        assert (
            after.post("/screen/hand-back", json={"task_id": owner["task_id"]}).status_code == 200
        )
        assert after.post("/browser/snapshot", json=owner).json()["url"] == f"{pages}/pricing.html"


def test_broker_sleep_controls_require_the_service_key(service: TestClient) -> None:
    for path in ("/machine/prepare-sleep", "/machine/resume"):
        assert (
            service.post(
                path,
                json={"idle_for": 0} if path.endswith("prepare-sleep") else {},
                headers={"Authorization": "Bearer wrong-key"},
            ).status_code
            == 401
        )
    assert service.get("/activity").json()["sleeping"] is False


def test_a_managed_command_between_http_requests_keeps_the_computer_awake(
    service: TestClient,
) -> None:
    owner = {**ASKER, "task_id": "command-sleep", "epoch": 1}
    assert service.post("/tasks/claim", json=owner).status_code == 200
    command = {**owner, "command_id": "held-command", "command": "sleep 30", "timeout": 60}
    assert service.post("/terminal/start", json=command).json()["status"] == "running"
    try:
        assert service.post("/machine/prepare-sleep", json={"idle_for": 0}).json() == {
            "prepared": False
        }
        assert service.get("/activity").json()["idle_for"] == 0
    finally:
        assert service.post("/terminal/stop", json=owner).status_code == 200


def test_failed_browser_save_can_resume_and_accept_new_work(
    service: TestClient, data_dir: Path, pages: str
) -> None:
    assert (
        service.post(
            "/browser/navigate", json={**ASKER, "url": f"{pages}/pricing.html"}
        ).status_code
        == 200
    )
    assert service.post("/browser/release", json=ASKER).status_code == 200
    # An unusable destination models a disk error without replacing the browser driver.
    saved_page = data_dir / "browser-profile" / "atlas-page.json"
    saved_page.mkdir()
    with pytest.raises(OSError):
        service.post("/machine/prepare-sleep", json={"idle_for": 0})
    assert service.get("/activity").json()["sleeping"] is True
    assert service.post("/browser/snapshot", json=ASKER).status_code == 503
    saved_page.rmdir()
    assert service.post("/machine/resume").status_code == 200
    reopened = service.post("/browser/navigate", json={**ASKER, "url": f"{pages}/buttons.html"})
    assert reopened.status_code == 200
    assert reopened.json()["url"] == f"{pages}/buttons.html"
