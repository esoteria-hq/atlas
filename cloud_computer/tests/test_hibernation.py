"""Retained browser state crosses recovery only after current authority is reconciled."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cloud_computer.app import create_app
from cloud_computer.keys import hash_of
from tests.conftest import ASKER, KEY
from tests.page_view import ref


class FencePeer:
    """The external privileged OS peer; real cgroup behavior belongs to Linux conformance."""

    def __init__(self) -> None:
        self.release = ""
        self.released = False
        self.suspend_offset = 0
        self.held = False
        self.thawed: list[str] = []
        self.killed: list[str] = []

    async def ask(self, operation: str, operation_id: str, groups: list[str]) -> dict[str, object]:
        if operation == "status":
            return {
                "ok": True,
                "release": self.release,
                "held": self.held,
                "operation_id": operation_id,
                "suspend_offset": self.suspend_offset,
            }
        if operation == "release":
            self.released = True
            self.held = False
            self.thawed = groups
        if operation == "kill":
            self.killed.extend(groups)
        if operation == "freeze":
            self.held = True
        return {"ok": True}


def test_unsaved_form_and_private_hold_survive_reconciliation(tmp_path: Path, pages: str) -> None:
    fence = FencePeer()
    app = create_app(
        data_dir=tmp_path, key_hash=hash_of(KEY), headless=True, workload_control=fence
    )
    owner = {**ASKER, "task_id": "retained-form", "epoch": 1}
    identity = "b" * 32
    with TestClient(app, headers={"Authorization": f"Bearer {KEY}"}) as service:
        assert service.post("/tasks/claim", json=owner).status_code == 200
        page = service.post("/browser/navigate", json={**owner, "url": f"{pages}/form.html"}).json()
        name = ref(page["snapshot"], "textbox", "Name")
        assert (
            service.post(
                "/browser/type", json={**owner, "ref": name, "text": "Unsaved lead"}
            ).status_code
            == 200
        )
        assert service.post("/browser/release", json=owner).status_code == 200
        assert (
            service.post("/screen/take-over", json={"task_id": owner["task_id"]}).status_code == 200
        )
        prepared = service.post(
            "/machine/prepare-sleep",
            json={"idle_for": 0, "mode": "hibernate", "operation_id": identity},
        )
        assert prepared.status_code == 200, prepared.text
        assert prepared.json()["mode"] == "hibernate"
        assert service.post("/machine/resume").json()["phase"] == "updating"
        assert not fence.released
        fence.release = "development"
        fence.suspend_offset = 3600
        resumed = service.post("/machine/resume")
        assert resumed.json()["restore"] == "memory"
        assert service.post("/browser/snapshot", json=owner).status_code == 503
        assert (
            service.post(
                "/machine/reconcile", json={"operation_id": identity, "tasks": []}
            ).status_code
            == 409
        )
        response = service.post(
            "/machine/reconcile",
            json={
                "operation_id": identity,
                "tasks": [
                    {"task_id": owner["task_id"], "epoch": 1, "state": "retained", "active": True}
                ],
            },
        )
        assert response.status_code == 200, response.text
        assert fence.released
        repeated = service.post("/machine/resume").json()
        assert repeated["operation_id"] == identity
        assert repeated["phase"] == "awake"
        assert (
            service.post(
                "/tasks/heartbeat", json={"tasks": [{"task_id": owner["task_id"], "epoch": 1}]}
            ).json()["rejected"]
            == []
        )
        assert (
            service.get("/screen/control", params={"task_id": owner["task_id"]}).json()["holder"]
            == "rep"
        )
        assert service.post("/browser/snapshot", json=owner).status_code == 409
        assert service.post("/tasks/claim", json=owner).status_code == 200
        assert (
            service.post("/screen/hand-back", json={"task_id": owner["task_id"]}).status_code == 200
        )
        assert (
            service.post("/browser/press", json={**owner, "key": "ArrowRight"}).status_code == 409
        )
        assert (
            service.post(
                "/browser/type", json={**owner, "ref": name, "text": "Stale input"}
            ).status_code
            == 409
        )
        assert "Unsaved lead" in service.post("/browser/snapshot", json=owner).json()["snapshot"]
        assert service.post("/browser/release", json=owner).status_code == 200
        ordinary = service.post("/machine/prepare-sleep", json={"idle_for": 0, "mode": "stop"})
        assert ordinary.json()["prepared"] is True
        assert service.post("/machine/resume").json() == {"released": True}


@pytest.mark.parametrize("current", ["retained", "stopped", "deleted"])
def test_cold_recovery_applies_task_changes_from_while_asleep(
    tmp_path: Path, pages: str, current: str
) -> None:
    fence = FencePeer()
    owner = {**ASKER, "task_id": "changed-while-asleep", "epoch": 1}
    identity = "c" * 32

    def service() -> TestClient:
        return TestClient(
            create_app(
                data_dir=tmp_path, key_hash=hash_of(KEY), headless=True, workload_control=fence
            ),
            headers={"Authorization": f"Bearer {KEY}"},
        )

    with service() as before:
        assert before.post("/tasks/claim", json=owner).status_code == 200
        assert (
            before.post(
                "/browser/navigate", json={**owner, "url": f"{pages}/pricing.html"}
            ).status_code
            == 200
        )
        assert (
            before.post(
                "/files/write", json={**owner, "path": "work/kept.txt", "content": "Saved work"}
            ).status_code
            == 200
        )
        assert before.post("/browser/release", json=owner).status_code == 200
        assert before.post(
            "/machine/prepare-sleep",
            json={"mode": "hibernate", "operation_id": identity, "idle_for": 0},
        ).json()["prepared"]
        if current != "retained":
            assert (
                before.post(
                    "/tasks/" + ("delete" if current == "deleted" else "stop"), json=owner
                ).status_code
                == 200
            )
    fence.release = "development"
    with service() as after:
        resumed = after.post("/machine/resume").json()
        assert resumed["restore"] == "cold"
        assert "unsaved" in resumed["reason"]
        assert (
            after.post(
                "/machine/reconcile",
                json={
                    "operation_id": identity,
                    "tasks": [
                        {
                            "task_id": owner["task_id"],
                            "session_id": ASKER["session_id"],
                            "epoch": 1,
                            "state": "retained",
                        }
                    ],
                },
            ).status_code
            == 200
        )
        assert not fence.thawed, "A fresh guard cannot own the previous guard's processes"
        assert after.post("/tasks/claim", json=owner).status_code == (
            200 if current == "retained" else 409
        )
        if current == "retained":
            assert (
                after.post("/browser/press", json={**owner, "key": "ArrowRight"}).status_code == 409
            )
        info = after.post(
            "/files/info", json={"task_id": owner["task_id"], "epoch": 1, "path": "work/kept.txt"}
        )
        assert info.status_code == (409 if current == "deleted" else 200), info.text
        if current == "deleted":
            assert after.post("/tasks/claim", json={**owner, "epoch": 2}).status_code == 409


@pytest.mark.parametrize("active", [False, True])
@pytest.mark.parametrize("stopped_during_sleep", [False, True])
def test_current_newer_execution_can_recover_its_checkpoint_after_memory_wake(
    tmp_path: Path, pages: str, active: bool, stopped_during_sleep: bool
) -> None:
    fence = FencePeer()
    app = create_app(
        data_dir=tmp_path, key_hash=hash_of(KEY), headless=True, workload_control=fence
    )
    owner = {**ASKER, "task_id": "checkpoint-continuation", "epoch": 1}
    identity = "c" * 32
    with TestClient(app, headers={"Authorization": f"Bearer {KEY}"}) as service:
        assert service.post("/tasks/claim", json=owner).status_code == 200
        opened = service.post("/browser/navigate", json={**owner, "url": f"{pages}/form.html"})
        assert opened.status_code == 200, opened.text
        assert (
            service.post(
                "/files/write",
                json={**owner, "path": "work/checkpoint.json", "content": '{"accounts":5}'},
            ).status_code
            == 200
        )
        assert service.post("/browser/release", json=owner).status_code == 200
        assert (
            service.post(
                "/machine/prepare-sleep",
                json={"idle_for": 0, "mode": "hibernate", "operation_id": identity},
            ).status_code
            == 200
        )
        if stopped_during_sleep:
            assert service.post("/tasks/stop", json=owner).status_code == 200
        fence.release = "development"
        fence.suspend_offset = 3600
        assert service.post("/machine/resume").json()["restore"] == "memory"
        newer = {**owner, "epoch": 2}
        recovered = service.post(
            "/machine/reconcile",
            json={
                "operation_id": identity,
                "tasks": [
                    {"task_id": owner["task_id"], "epoch": 2, "state": "retained", "active": active}
                ],
            },
        )
        assert recovered.status_code == 200
        checkpoint = service.post(
            "/files/read",
            json={"task_id": owner["task_id"], "epoch": 2, "path": "work/checkpoint.json"},
        )
        assert checkpoint.status_code == 200
        assert checkpoint.content == b'{"accounts":5}'
        assert (
            service.post(
                "/files/read",
                json={"task_id": owner["task_id"], "epoch": 1, "path": "work/checkpoint.json"},
            ).status_code
            == 409
        )

        if not active:
            assert (
                service.post(
                    "/terminal/start",
                    json={**newer, "command": "true", "timeout": 1, "command_id": "no-lease"},
                ).status_code
                == 409
            )
        assert service.post("/tasks/claim", json=newer).status_code == 200
