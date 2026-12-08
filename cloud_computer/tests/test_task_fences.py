"""Cloud task ownership rejects stale operations and records explicit Stop."""

import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cloud_computer.leases import Leases


def test_a_new_owner_and_stop_fence_older_cloud_operations(service: TestClient, pages: str) -> None:
    owner = {"session_id": "fenced", "trigger": "chat", "task_id": "fenced", "epoch": 1}
    claim = service.post("/tasks/claim", json=owner)
    assert claim.status_code == 200
    assert (
        service.post("/browser/navigate", json={**owner, "url": f"{pages}/form.html"}).status_code
        == 200
    )
    newer = {**owner, "epoch": 2}
    assert service.post("/tasks/claim", json=newer).status_code == 200
    assert service.post("/browser/snapshot", json=owner).status_code == 409
    assert (
        service.post(
            "/files/write", json={**owner, "path": "work/stale.txt", "content": "old"}
        ).status_code
        == 409
    )
    assert service.post("/browser/snapshot", json=newer).status_code == 200
    assert service.post("/tasks/stop", json=newer).status_code == 200
    assert (
        service.post(
            "/terminal/start",
            json={**newer, "command_id": "late", "command": "touch late", "timeout": 3},
        ).status_code
        == 409
    )
    assert service.post("/tasks/claim", json=owner).status_code == 409


def test_deleted_tasks_cannot_be_claimed_or_recreate_files(service: TestClient) -> None:
    owner = {"session_id": "deleted", "trigger": "chat", "task_id": "deleted", "epoch": 1}
    assert service.post("/tasks/claim", json=owner).status_code == 200
    assert (
        service.post(
            "/files/write", json={**owner, "path": "work/report.txt", "content": "private"}
        ).status_code
        == 200
    )
    assert service.post("/tasks/delete", json=owner).status_code == 200
    assert service.post("/tasks/delete", json=owner).status_code == 200
    assert service.post("/tasks/claim", json={**owner, "epoch": 10}).status_code == 409
    assert (
        service.post("/files/lines", json={**owner, "path": "work/report.txt"}).status_code == 409
    )


def test_a_delayed_stop_cannot_cancel_a_newer_execution(service: TestClient) -> None:
    owner = {"session_id": "late-stop", "trigger": "chat", "task_id": "late-stop", "epoch": 1}
    assert service.post("/tasks/claim", json=owner).status_code == 200
    newer = {**owner, "epoch": 2}
    assert service.post("/tasks/claim", json=newer).status_code == 200
    command = {**newer, "command_id": "new-work", "command": "sleep 10", "timeout": 30}
    assert service.post("/terminal/start", json=command).status_code == 200
    assert service.post("/tasks/stop", json=owner).status_code == 200
    status = service.post("/terminal/status", json={**newer, "command_id": "new-work"})
    assert status.status_code == 200
    assert status.json()["status"] == "running"
    assert service.post("/tasks/stop", json=newer).status_code == 200
    assert service.post("/tasks/claim", json=newer).status_code == 409


def test_stop_only_cancels_the_selected_task_in_one_session(service: TestClient) -> None:
    a = {"session_id": "shared-chat", "trigger": "chat", "task_id": "stop-a", "epoch": 1}
    b = {**a, "task_id": "keep-b"}
    for owner in (a, b):
        assert service.post("/tasks/claim", json=owner).status_code == 200
        assert (
            service.post(
                "/terminal/start",
                json={
                    **owner,
                    "command_id": owner["task_id"],
                    "command": "sleep 10",
                    "timeout": 30,
                },
            ).status_code
            == 200
        )
    assert service.post("/tasks/stop", json=a).status_code == 200
    current = service.post("/terminal/status", json={**b, "command_id": b["task_id"]})
    assert current.status_code == 200
    assert current.json()["status"] == "running"


def test_hour_ceiling_checkpoints_commands_and_refuses_new_dispatch(service: TestClient) -> None:
    owner = {"session_id": "ceiling", "trigger": "chat", "task_id": "ceiling", "epoch": 1}
    assert service.post("/tasks/claim", json=owner).status_code == 200
    assert (
        service.post(
            "/terminal/start",
            json={
                **owner,
                "command_id": "drain",
                "command": "sleep 10",
                "timeout": 30,
            },
        ).status_code
        == 200
    )
    assert service.post("/machine/quiesce").status_code == 200
    assert service.post("/tasks/claim", json={**owner, "epoch": 2}).status_code == 409
    assert (
        service.post(
            "/files/write",
            json={
                **owner,
                "path": "work/late.txt",
                "content": "late",
            },
        ).status_code
        == 409
    )


def test_the_service_started_again_after_the_hour_ceiling_takes_claims(data_dir: Path) -> None:
    from tests.conftest import service_on

    owner = {"session_id": "ceiling", "trigger": "chat", "task_id": "ceiling", "epoch": 1}
    with service_on(data_dir) as before:
        assert before.post("/tasks/claim", json=owner).status_code == 200
        assert before.post("/machine/quiesce").status_code == 200
    with service_on(data_dir) as after:
        claimed = after.post("/tasks/claim", json={**owner, "epoch": 2})
        assert claimed.status_code == 200, claimed.text


def test_an_expired_execution_cannot_dispatch_or_renew_its_old_epoch(
    service: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import time

    owner = {"session_id": "expired", "trigger": "chat", "task_id": "expired", "epoch": 1}
    assert service.post("/tasks/claim", json=owner).status_code == 200
    real_time = time.time
    monkeypatch.setattr(time, "time", lambda: real_time() + 95)
    assert (
        service.post(
            "/files/write", json={**owner, "path": "work/late", "content": "late"}
        ).status_code
        == 409
    )
    assert service.post(
        "/tasks/heartbeat", json={"tasks": [{"task_id": "expired", "epoch": 1}]}
    ).json() == {"rejected": ["expired"]}
    assert service.post("/tasks/claim", json=owner).status_code == 409
    newer = {**owner, "epoch": 2}
    assert service.post("/tasks/claim", json=newer).status_code == 200
    assert (
        service.post(
            "/files/write", json={**newer, "path": "work/fresh", "content": "fresh"}
        ).status_code
        == 200
    )


def test_a_stale_heartbeat_does_not_block_another_live_task(
    service: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import time

    a = {"session_id": "dead", "trigger": "chat", "task_id": "dead", "epoch": 1}
    b = {**a, "session_id": "live", "task_id": "live"}
    for owner in (a, b):
        assert service.post("/tasks/claim", json=owner).status_code == 200
    assert service.post("/tasks/stop", json=a).status_code == 200
    real_time = time.time
    monkeypatch.setattr(time, "time", lambda: real_time() + 50)
    heartbeat = service.post(
        "/tasks/heartbeat",
        json={
            "tasks": [
                {"task_id": "dead", "epoch": 1},
                {"task_id": "live", "epoch": 1},
            ]
        },
    )
    assert heartbeat.status_code == 200
    assert heartbeat.json() == {"rejected": ["dead"]}
    monkeypatch.setattr(time, "time", lambda: real_time() + 100)
    assert (
        service.post("/files/write", json={**b, "path": "work/live", "content": "live"}).status_code
        == 200
    )


def test_saved_command_receipt_survives_release_without_reopening_execution(
    service: TestClient,
) -> None:
    owner = {"session_id": "receipt", "trigger": "chat", "task_id": "receipt", "epoch": 1}
    assert service.post("/tasks/claim", json=owner).status_code == 200
    started = service.post(
        "/terminal/start",
        json={**owner, "command_id": "once", "command": "printf receipt", "timeout": 5},
    )
    assert started.status_code == 200
    assert service.post("/browser/release", json=owner).status_code == 200
    receipt = service.post("/terminal/status", json={**owner, "command_id": "once"})
    assert receipt.status_code == 200
    assert receipt.json()["command_id"] == "once"
    assert service.post("/tasks/stop", json=owner).status_code == 200
    assert service.post("/terminal/status", json={**owner, "command_id": "once"}).status_code == 200
    assert (
        service.post(
            "/terminal/start",
            json={**owner, "command_id": "late", "command": "printf late", "timeout": 5},
        ).status_code
        == 409
    )
    newer = {**owner, "epoch": 2}
    assert service.post("/tasks/claim", json=newer).status_code == 200
    assert service.post("/terminal/status", json={**owner, "command_id": "once"}).status_code == 409
    assert service.post("/terminal/status", json={**newer, "command_id": "once"}).status_code == 200
    assert (
        service.post(
            "/terminal/status", json={**newer, "task_id": "other", "command_id": "once"}
        ).status_code
        != 200
    )
    assert service.post("/tasks/delete", json=newer).status_code == 200
    assert service.post("/terminal/status", json={**newer, "command_id": "once"}).status_code == 409


def test_a_tasks_next_execution_reads_its_files_before_claiming_and_the_older_one_is_fenced(
    service: TestClient,
) -> None:
    owner = {"session_id": "woken", "trigger": "chat", "task_id": "woken", "epoch": 1}
    assert service.post("/tasks/claim", json=owner).status_code == 200
    written = service.post("/files/write", json={**owner, "path": "work/kept.txt", "content": "k"})
    assert written.status_code == 200
    started = service.post(
        "/terminal/start",
        json={**owner, "command_id": "kept", "command": "printf kept", "timeout": 5},
    )
    assert started.status_code == 200
    assert service.post("/browser/release", json=owner).status_code == 200
    woken = {**owner, "epoch": 2}
    kept = {"task_id": "woken", "path": "work/kept.txt"}

    info = service.post("/files/info", json={**kept, "epoch": 2})
    receipt = service.post("/terminal/status", json={**woken, "command_id": "kept"})

    assert info.status_code == 200, info.text
    assert receipt.status_code == 200, receipt.text
    assert service.post("/tasks/claim", json=woken).status_code == 200
    assert service.post("/files/info", json={**kept, "epoch": 1}).status_code == 409
    assert service.post("/tasks/delete", json=woken).status_code == 200
    assert service.post("/files/info", json={**kept, "epoch": 3}).status_code == 409


def test_a_tasks_first_execution_reads_files_before_it_ever_acts_and_a_deleted_one_never(
    service: TestClient, data_dir: Path
) -> None:
    saved = data_dir / "home" / "coding-jobs" / "job-1" / "atlas-artifacts" / "shot.png"
    saved.parent.mkdir(parents=True)
    saved.write_bytes(b"\x89PNG shot")
    shot = "~/coding-jobs/job-1/atlas-artifacts/shot.png"
    fresh = {"task_id": "next-message", "folder": "chats/Site", "path": shot}

    info = service.post("/files/info", json={**fresh, "epoch": 1})
    read = service.post("/files/read", json={**fresh, "epoch": 1})

    assert info.status_code == 200, info.text
    assert read.status_code == 200, read.text
    acting = {"session_id": "jobs", "trigger": "chat", "task_id": "next-message", "epoch": 2}
    assert service.post("/tasks/claim", json=acting).status_code == 200
    assert service.post("/files/info", json={**fresh, "epoch": 1}).status_code == 409
    assert service.post("/tasks/delete", json=acting).status_code == 200
    assert service.post("/files/info", json={**fresh, "epoch": 3}).status_code == 409


def test_claims_for_one_task_at_the_same_moment_all_succeed(tmp_path: Path) -> None:
    leases = Leases(tmp_path)
    failures: list[BaseException] = []

    def claim_often() -> None:
        try:
            for _ in range(40):
                leases.claim("together", 1)
        except BaseException as error:  # noqa: BLE001 - the test reports any failure
            failures.append(error)

    threads = [threading.Thread(target=claim_often) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert failures == []
    assert leases.active("together")


def test_browser_only_claim_and_stop_keep_the_tasks_commands_and_artifacts_alive(
    service: TestClient, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    import time

    first = {"session_id": "chained", "trigger": "chat", "task_id": "msg-1", "epoch": 1}
    assert service.post("/tasks/claim", json=first).status_code == 200
    assert (
        service.post(
            "/terminal/start",
            json={**first, "command_id": "bg-1", "command": "sleep 30", "timeout": 60},
        ).status_code
        == 200
    )
    assert (
        service.post(
            "/files/write", json={**first, "path": "work/out.txt", "content": "kept"}
        ).status_code
        == 200
    )
    second = {**first, "epoch": 2}
    assert service.post("/tasks/claim", json={**second, "browser_only": True}).status_code == 200
    assert (
        service.post("/browser/navigate", json={**second, "url": f"{pages}/form.html"}).status_code
        == 200
    )
    assert service.post("/browser/snapshot", json=first).status_code == 409

    status = service.post("/terminal/status", json={**first, "command_id": "bg-1"})
    assert status.status_code == 200, status.text
    assert status.json()["status"] == "running"
    info = service.post(
        "/files/info", json={"task_id": "msg-1", "epoch": 1, "path": "work/out.txt"}
    )
    assert info.status_code == 200, info.text

    real_time = time.time
    monkeypatch.setattr(time, "time", lambda: real_time() + 50)
    heartbeat = service.post(
        "/tasks/heartbeat",
        json={"tasks": [{"task_id": "msg-1", "epoch": 2, "browser_only": True}]},
    )
    assert heartbeat.status_code == 200, heartbeat.text
    assert heartbeat.json() == {"rejected": []}
    monkeypatch.setattr(time, "time", lambda: real_time() + 100)
    assert service.post("/browser/snapshot", json=second).status_code == 200

    assert service.post("/tasks/stop", json={**second, "browser_only": True}).status_code == 200
    assert service.post("/browser/snapshot", json=second).status_code == 409
    assert service.post("/tasks/claim", json={**second, "browser_only": True}).status_code == 409

    still = service.post("/terminal/status", json={**first, "command_id": "bg-1"})
    assert still.status_code == 200, still.text
    assert still.json()["status"] == "running"

    third = {**first, "epoch": 3}
    assert service.post("/tasks/claim", json={**third, "browser_only": True}).status_code == 200
    assert service.post("/browser/snapshot", json=third).status_code == 200

    assert service.post("/tasks/delete", json=first).status_code == 200
    assert service.post("/browser/snapshot", json=third).status_code == 409
    assert service.post("/terminal/status", json={**first, "command_id": "bg-1"}).status_code == 409
