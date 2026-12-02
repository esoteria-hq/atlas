"""Task workspaces through the cloud computer's public file routes."""

from fastapi.testclient import TestClient


def test_tasks_cannot_read_or_replace_another_tasks_file(service: TestClient) -> None:
    first = {"session_id": "a", "trigger": "chat", "task_id": "task-a"}
    second = {"session_id": "b", "trigger": "job", "task_id": "task-b"}
    assert (
        service.post(
            "/files/write", json={**first, "path": "work/report.txt", "content": "A"}
        ).status_code
        == 200
    )
    missing = service.post("/files/lines", json={**second, "path": "work/report.txt"})
    assert missing.status_code == 404
    assert (
        service.post(
            "/files/write", json={**second, "path": "work/report.txt", "content": "B"}
        ).status_code
        == 200
    )
    original = service.post("/files/lines", json={**first, "path": "work/report.txt"})
    assert original.json()["lines"] == ["A"]


def test_stopped_artifacts_can_be_read_without_restarting_execution(
    service: TestClient,
) -> None:
    owner = {
        "session_id": "stopped-files",
        "trigger": "chat",
        "task_id": "stopped-files",
        "epoch": 1,
    }
    assert service.post("/tasks/claim", json=owner).status_code == 200
    assert (
        service.post(
            "/files/write",
            json={**owner, "path": "work/partial.txt", "content": "Useful partial work"},
        ).status_code
        == 200
    )
    assert service.post("/tasks/stop", json=owner).status_code == 200
    assert (
        service.post(
            "/files/read",
            json={"task_id": owner["task_id"], "epoch": owner["epoch"], "path": "work/partial.txt"},
        ).text
        == "Useful partial work"
    )
    assert (
        service.post(
            "/files/info",
            json={"task_id": owner["task_id"], "epoch": owner["epoch"], "path": "work/partial.txt"},
        ).status_code
        == 200
    )
    assert (
        service.post(
            "/files/write", json={**owner, "path": "work/partial.txt", "content": "Late"}
        ).status_code
        == 409
    )
    assert service.post("/tasks/claim", json=owner).status_code == 409
    assert service.post("/tasks/delete", json=owner).status_code == 200
    assert (
        service.post(
            "/files/read",
            json={"task_id": owner["task_id"], "epoch": owner["epoch"], "path": "work/partial.txt"},
        ).status_code
        == 409
    )


def test_versioned_text_overwrite_refuses_a_changed_or_missing_source(service: TestClient) -> None:
    import hashlib

    owner = {"session_id": "versions", "trigger": "chat", "task_id": "versions"}
    path = "work/notes.txt"
    assert (
        service.post(
            "/files/write", json={**owner, "path": path, "content": "Original"}
        ).status_code
        == 200
    )
    original = hashlib.sha256(b"Original").hexdigest()
    changed = service.post(
        "/files/write",
        json={**owner, "path": path, "content": "Revised", "expected_digest": original},
    )
    assert changed.status_code == 200, changed.text
    stale = service.post(
        "/files/write",
        json={**owner, "path": path, "content": "Stale", "expected_digest": original},
    )
    assert stale.status_code == 409
    assert service.post("/files/lines", json={**owner, "path": path}).json()["lines"] == ["Revised"]
    missing = service.post(
        "/files/write",
        json={**owner, "path": "work/missing.txt", "content": "Stale", "expected_digest": original},
    )
    assert missing.status_code == 409
