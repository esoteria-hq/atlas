"""Private code transfer into a task's checkout exports only committed Git files."""

import base64
import hashlib
import json

import pytest
from fastapi.testclient import TestClient

from cloud_computer.repository_helper import safe_path


def test_checkout_edit_commit_export_and_unsafe_paths(service: TestClient) -> None:
    owner = {"session_id": "code", "task_id": "code-task", "trigger": "chat"}
    checkout = {
        "checkout_id": "a" * 32,
        "path": "work/repositories/" + "a" * 32,
        "action": "checkout",
        "entries": [
            {
                "path": "README.md",
                "mode": "100644",
                "content": base64.b64encode(b"hello\n").decode(),
                "sha": "",
            }
        ],
    }
    saved = service.post("/repositories/work", json={**owner, **checkout})
    assert saved.status_code == 200, saved.text
    assert saved.json()["tree"]
    read = service.post(
        "/files/read", json={"task_id": "code-task", "path": str(checkout["path"]) + "/README.md"}
    )
    assert read.content == b"hello\n"
    command = service.post(
        "/terminal/run",
        json={
            **owner,
            "command": "cd repositories/"
            + "a" * 32
            + (
                " && printf 'fixed\\n' > README.md && "
                "git add README.md && git -c user.name=Atlas "
                "-c user.email=atlas@localhost commit -m fix"
            ),
            "timeout": 30,
        },
    )
    assert command.status_code == 200, command.text
    exported = service.post(
        "/repositories/work",
        json={
            **owner,
            "checkout_id": "a" * 32,
            "path": checkout["path"],
            "action": "export",
            "entries": [],
        },
    )
    assert exported.status_code == 200, exported.text
    artifact = service.post(
        "/files/read", json={"task_id": "code-task", "path": exported.json()["path"]}
    )
    snapshot = json.loads(artifact.content)
    assert base64.b64decode(snapshot["entries"][0]["content"]) == b"fixed\n"
    assert hashlib.sha256(artifact.content).hexdigest() == exported.json()["digest"]
    unsafe = service.post(
        "/repositories/work",
        json={
            **owner,
            **checkout,
            "checkout_id": "b" * 32,
            "path": "work/repositories/" + "b" * 32,
            "entries": [{"path": "../outside", "mode": "100644", "content": "", "sha": ""}],
        },
    )
    assert unsafe.status_code == 400, unsafe.text


def test_a_checkout_in_the_task_folder_is_reached_by_every_task_of_the_chat(
    service: TestClient,
) -> None:
    folder = {"session_id": "code", "trigger": "chat", "folder": "chats/fix the readme"}
    path = "repositories/" + "c" * 32
    saved = service.post(
        "/repositories/work",
        json={
            **folder,
            "task_id": "first-task",
            "checkout_id": "c" * 32,
            "path": path,
            "action": "checkout",
            "entries": [
                {
                    "path": "README.md",
                    "mode": "100644",
                    "content": base64.b64encode(b"hello\n").decode(),
                    "sha": "",
                }
            ],
        },
    )
    assert saved.status_code == 200, saved.text

    later = {**folder, "task_id": "later-task"}
    reading = {"task_id": "later-task", "folder": folder["folder"]}
    read = service.post("/files/read", json={**reading, "path": path + "/README.md"})
    assert read.content == b"hello\n"
    exported = service.post(
        "/repositories/work",
        json={**later, "checkout_id": "c" * 32, "path": path, "action": "export", "entries": []},
    )
    assert exported.status_code == 200, exported.text
    artifact = service.post("/files/read", json={**reading, "path": exported.json()["path"]})
    assert hashlib.sha256(artifact.content).hexdigest() == exported.json()["digest"]


def test_safe_path_rejects_nul_byte_and_allows_literal_backslash_zero() -> None:
    with pytest.raises(ValueError, match="unsafe"):
        safe_path("dir/file\0.txt")
    assert safe_path(r"dir/file\0.txt") == r"dir/file\0.txt"
