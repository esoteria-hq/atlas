"""Capacity admission pauses new growth while keeping the files already saved."""

from fastapi.testclient import TestClient


def test_storage_at_its_reserve_keeps_the_existing_file(service: TestClient) -> None:
    owner = {"session_id": "quota", "task_id": "quota-task", "trigger": "chat"}
    saved = service.post("/files/write", json={**owner, "path": "work/keep.txt", "content": "keep"})
    assert saved.status_code == 200, saved.text
    policy = service.post("/storage/configure", json={"project_bytes": 4, "free_bytes": 1024**5})
    assert policy.status_code == 200, policy.text
    refused = service.post("/files/write", json={**owner, "path": "work/extra.txt", "content": "x"})
    assert refused.status_code == 400
    assert "reserve" in refused.json()["error"]
    kept = service.post("/files/read", json={"task_id": "quota-task", "path": "work/keep.txt"})
    assert kept.content == b"keep"
