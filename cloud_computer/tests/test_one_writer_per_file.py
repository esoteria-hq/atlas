"""One writer per file in the home folder: while a running task holds a file it changed, another
task's change to it is refused naming the holder, through the cloud computer's public routes."""

import time
from collections.abc import Mapping
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cloud_computer.app import create_app
from cloud_computer.keys import hash_of
from tests.conftest import KEY

MONDAY = {
    "session_id": "monday",
    "trigger": "chat",
    "task_id": "monday-task",
    "epoch": 1,
    "folder": "chats/Monday leads",
}
TUESDAY = {
    "session_id": "tuesday",
    "trigger": "chat",
    "task_id": "tuesday-task",
    "epoch": 1,
    "folder": "chats/Tuesday follow-ups",
}
LEADS = "~/chats/Monday leads/leads.csv"


def claimed(service: TestClient, *tasks: Mapping[str, object]) -> None:
    for task in tasks:
        fields = {key: task[key] for key in ("session_id", "trigger", "task_id", "epoch")}
        assert service.post("/tasks/claim", json=fields).status_code == 200


def test_a_second_task_changing_a_held_file_is_refused_naming_the_holder(
    service: TestClient,
) -> None:
    claimed(service, MONDAY, TUESDAY)
    service.post("/files/write", json={**MONDAY, "path": "leads.csv", "content": "Acme"})
    service.post("/files/lines", json={**TUESDAY, "path": LEADS})

    refused = service.post("/files/write", json={**TUESDAY, "path": LEADS, "content": "Globex"})

    assert refused.status_code == 409
    assert refused.json()["error"] == (
        "~/chats/Monday leads/leads.csv is being changed by the chat 'Monday leads'. Read it, "
        "wait until that chat is done, or write a copy under another name."
    )
    read = service.post("/files/lines", json={**TUESDAY, "path": LEADS})
    assert read.json()["lines"] == ["Acme"]


@pytest.mark.parametrize(
    ("route", "change"),
    [
        ("/files/patch", {"path": LEADS, "old_string": "Acme", "new_string": "Globex"}),
        ("/files/delete", {"path": LEADS}),
        ("/files/delete", {"path": "~/chats/Monday leads"}),
        ("/files/upload", {"path": LEADS, "content_base64": "QQ==", "offset": 0, "end": True}),
    ],
)
def test_every_kind_of_change_to_a_held_file_is_refused(
    service: TestClient, route: str, change: dict[str, object]
) -> None:
    claimed(service, MONDAY, TUESDAY)
    service.post("/files/write", json={**MONDAY, "path": "leads.csv", "content": "Acme"})
    service.post("/files/lines", json={**TUESDAY, "path": LEADS})

    refused = service.post(route, json={**TUESDAY, **change})

    assert refused.status_code == 409
    assert "being changed by the chat 'Monday leads'" in refused.json()["error"]
    assert service.post("/files/lines", json={**MONDAY, "path": "leads.csv"}).json()["lines"] == [
        "Acme"
    ]


def test_a_file_a_routine_uploaded_is_held_by_that_routine(service: TestClient) -> None:
    routine = {**MONDAY, "folder": "routines/Nightly leads"}
    claimed(service, routine, TUESDAY)
    uploaded = service.post(
        "/files/upload",
        json={
            **routine,
            "path": "~/uploads/deck.txt",
            "content_base64": "QQ==",
            "offset": 0,
            "end": True,
        },
    )
    assert uploaded.status_code == 200
    service.post("/files/lines", json={**TUESDAY, "path": "~/uploads/deck.txt"})

    refused = service.post(
        "/files/write", json={**TUESDAY, "path": "~/uploads/deck.txt", "content": "B"}
    )

    assert refused.status_code == 409
    assert refused.json()["error"] == (
        "~/uploads/deck.txt is being changed by the routine 'Nightly leads'. Read it, wait "
        "until that routine is done, or write a copy under another name."
    )


def test_the_holder_keeps_changing_its_file_and_a_copy_goes_through(service: TestClient) -> None:
    claimed(service, MONDAY, TUESDAY)
    service.post("/files/write", json={**MONDAY, "path": "leads.csv", "content": "Acme"})

    again = service.post(
        "/files/patch",
        json={**MONDAY, "path": "leads.csv", "old_string": "Acme", "new_string": "Globex"},
    )
    copy = service.post(
        "/files/write", json={**TUESDAY, "path": "leads copy.csv", "content": "Globex"}
    )

    assert again.status_code == 200
    assert copy.status_code == 200


@pytest.mark.parametrize("ending", ["/tasks/stop", "/tasks/delete", "/browser/release"])
def test_the_hold_ends_when_its_task_ends_or_is_stopped(service: TestClient, ending: str) -> None:
    claimed(service, MONDAY, TUESDAY)
    service.post("/files/write", json={**MONDAY, "path": "leads.csv", "content": "Acme"})
    service.post("/files/lines", json={**TUESDAY, "path": LEADS})

    fields = {key: MONDAY[key] for key in ("session_id", "trigger", "task_id", "epoch")}
    assert service.post(ending, json=fields).status_code == 200
    if ending != "/tasks/delete":
        claimed(service, {**MONDAY, "epoch": 2})
    written = service.post("/files/write", json={**TUESDAY, "path": LEADS, "content": "Globex"})

    assert written.status_code == 200


def test_a_change_that_fails_takes_no_hold(service: TestClient) -> None:
    claimed(service, MONDAY, TUESDAY)
    service.post("/files/write", json={**TUESDAY, "path": LEADS, "content": "Acme"})
    service.post("/files/lines", json={**TUESDAY, "path": LEADS})
    service.post("/browser/release", json={**TUESDAY})
    claimed(service, {**TUESDAY, "epoch": 2})

    unread = service.post("/files/write", json={**MONDAY, "path": "leads.csv", "content": "B"})
    assert unread.status_code == 409
    written = service.post(
        "/files/write", json={**TUESDAY, "epoch": 2, "path": LEADS, "content": "Globex"}
    )

    assert written.status_code == 200


def test_the_hold_ends_after_as_long_idle_as_an_idle_task_browser(data_dir: Path) -> None:
    now = [1000.0]
    app = create_app(data_dir=data_dir, key_hash=hash_of(KEY), headless=True, clock=lambda: now[0])
    with TestClient(app, headers={"Authorization": f"Bearer {KEY}"}) as service:
        claimed(service, MONDAY, TUESDAY)
        service.post("/files/write", json={**MONDAY, "path": "leads.csv", "content": "Acme"})
        service.post("/files/lines", json={**TUESDAY, "path": LEADS})

        now[0] += 29 * 60
        claimed(service, MONDAY, TUESDAY)
        held = service.post("/files/write", json={**TUESDAY, "path": LEADS, "content": "B"})
        now[0] += 60
        claimed(service, MONDAY, TUESDAY)
        idle = service.post("/files/write", json={**TUESDAY, "path": LEADS, "content": "B"})

    assert held.status_code == 409
    assert idle.status_code == 200


def test_reading_keeps_the_tasks_existing_holds(data_dir: Path) -> None:
    now = [1000.0]
    app = create_app(data_dir=data_dir, key_hash=hash_of(KEY), headless=True, clock=lambda: now[0])
    with TestClient(app, headers={"Authorization": f"Bearer {KEY}"}) as service:
        claimed(service, MONDAY, TUESDAY)
        service.post("/files/write", json={**MONDAY, "path": "leads.csv", "content": "Acme"})
        service.post("/files/lines", json={**TUESDAY, "path": LEADS})

        now[0] += 29 * 60
        claimed(service, MONDAY, TUESDAY)
        read = service.post("/files/lines", json={**MONDAY, "path": "leads.csv"})
        now[0] += 60
        claimed(service, MONDAY, TUESDAY)
        refused = service.post("/files/write", json={**TUESDAY, "path": LEADS, "content": "B"})

    assert read.status_code == 200
    assert refused.status_code == 409, refused.text


def test_a_running_managed_command_keeps_its_tasks_file_holds(data_dir: Path) -> None:
    now = [1000.0]
    app = create_app(data_dir=data_dir, key_hash=hash_of(KEY), headless=True, clock=lambda: now[0])
    with TestClient(app, headers={"Authorization": f"Bearer {KEY}"}) as service:
        claimed(service, MONDAY, TUESDAY)
        service.post("/files/write", json={**MONDAY, "path": "leads.csv", "content": "Acme"})
        service.post("/files/lines", json={**TUESDAY, "path": LEADS})
        command = {**MONDAY, "command_id": "long-running"}
        started = service.post(
            "/terminal/start", json={**command, "command": "printf 'ready\\n'; sleep 600"}
        )
        assert started.status_code == 200, started.text
        try:
            deadline = time.monotonic() + 5
            status = service.post("/terminal/status", json=command)
            while "ready" not in status.json()["output"] and time.monotonic() < deadline:
                time.sleep(0.01)
                status = service.post("/terminal/status", json=command)
            assert "ready" in status.json()["output"], status.text
            now[0] += 30 * 60
            claimed(service, MONDAY, TUESDAY)
            refused = service.post("/files/write", json={**TUESDAY, "path": LEADS, "content": "B"})
        finally:
            service.post("/terminal/stop", json=command)

    assert refused.status_code == 409, refused.text


def test_a_file_in_a_folder_another_task_deleted_is_refused(service: TestClient) -> None:
    claimed(service, MONDAY, TUESDAY)
    service.post("/files/write", json={**MONDAY, "path": "leads.csv", "content": "Acme"})
    deleted = service.post("/files/delete", json={**MONDAY, "path": "~/chats/Monday leads"})
    assert deleted.status_code == 200

    refused = service.post(
        "/files/write", json={**TUESDAY, "path": "~/chats/Monday leads/q3.csv", "content": "Q3"}
    )

    assert refused.status_code == 409
    assert "being changed by the chat 'Monday leads'" in refused.json()["error"]
