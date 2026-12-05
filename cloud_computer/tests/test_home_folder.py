"""One home folder shared by every task, each task starting in its own task folder, through the
cloud computer's public file routes."""

import base64
import errno
import hashlib
import os
import time
from collections.abc import Iterator
from pathlib import Path
from typing import TypeAliasType, get_args

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from cloud_computer.cli_logins import HOME_FOLDERS
from cloud_computer.routes import ROUTES
from cloud_computer.terminal_sandbox import InHome, OldFolders, app_arguments, sandbox_arguments
from cloud_computer.workspaces import Workspaces
from tests.conftest import service_on

MONDAY = {"session_id": "monday", "trigger": "chat", "task_id": "monday-task"}
TUESDAY = {"session_id": "tuesday", "trigger": "chat", "task_id": "tuesday-task"}


def test_a_second_chat_reads_and_changes_the_first_chats_file_through_the_home_folder(
    service: TestClient,
) -> None:
    monday = {**MONDAY, "folder": "chats/Lead list"}
    tuesday = {**TUESDAY, "folder": "chats/Update the list"}
    written = service.post(
        "/files/write", json={**monday, "path": "leads.csv", "content": "Acme\nGlobex"}
    )
    assert written.status_code == 200
    assert written.json()["path"] == "~/chats/Lead list/leads.csv"

    read = service.post("/files/lines", json={**tuesday, "path": "~/chats/Lead list/leads.csv"})
    assert read.json()["lines"] == ["Acme", "Globex"]
    patched = service.post(
        "/files/patch",
        json={
            **tuesday,
            "path": "~/chats/Lead list/leads.csv",
            "old_string": "Globex",
            "new_string": "Initech",
        },
    )
    assert patched.status_code == 200

    again = service.post("/files/lines", json={**monday, "path": "leads.csv"})
    assert again.json()["lines"] == ["Acme", "Initech"]
    pinned = service.post(
        "/files/read",
        json={
            "task_id": TUESDAY["task_id"],
            "folder": "chats/Update the list",
            "path": "../Lead list/leads.csv",
        },
    )
    assert pinned.status_code == 404
    bytes_read = service.post(
        "/files/read",
        json={
            "task_id": TUESDAY["task_id"],
            "folder": "chats/Update the list",
            "path": "~/chats/Lead list/leads.csv",
        },
    )
    assert bytes_read.content == b"Acme\nInitech"


def test_a_routine_and_a_chat_share_the_home_folder(service: TestClient) -> None:
    routine = {**MONDAY, "folder": "routines/Nightly leads"}
    chat = {**TUESDAY, "folder": "chats/Refresh"}
    service.post("/files/write", json={**chat, "path": "notes/list.txt", "content": "Acme"})

    found = service.post("/files/search", json={**routine, "path": "~/chats", "pattern": "Acme"})

    assert found.json()["files"] == ["~/chats/Refresh/notes/list.txt"]


def test_a_routines_second_run_reads_its_first_runs_file_and_a_chats_file(
    service: TestClient,
) -> None:
    folder = "routines/Nightly leads"
    first_run = {"session_id": "run-1", "trigger": "job", "task_id": "run-1", "folder": folder}
    second_run = {"session_id": "run-2", "trigger": "job", "task_id": "run-2", "folder": folder}
    chat = {**TUESDAY, "folder": "chats/Monday leads"}
    service.post("/files/write", json={**first_run, "path": "leads.md", "content": "Acme"})
    service.post("/files/write", json={**chat, "path": "extra.csv", "content": "Globex"})

    mine = service.post("/files/lines", json={**second_run, "path": "leads.md"})
    theirs = service.post(
        "/files/lines", json={**second_run, "path": "~/chats/Monday leads/extra.csv"}
    )

    assert (mine.json()["lines"], theirs.json()["lines"]) == (["Acme"], ["Globex"])


@pytest.mark.parametrize(
    "folder",
    ["projects/Acme", "chats", "chats/", "chats/..", "chats/../../etc", "chats/a/b", "/chats/a"],
)
def test_a_folder_outside_chats_or_routines_or_climbing_out_is_refused(
    service: TestClient, folder: str
) -> None:
    refused = service.post(
        "/files/write", json={**MONDAY, "folder": folder, "path": "x.txt", "content": "A"}
    )
    read = service.post(
        "/files/read", json={"task_id": "monday-task", "folder": folder, "path": "x.txt"}
    )

    assert (refused.status_code, read.status_code) == (422, 422)


def test_a_request_with_no_folder_is_served_from_the_old_task_folders(
    service: TestClient,
) -> None:
    written = service.post(
        "/files/write", json={**MONDAY, "path": "work/report.txt", "content": "Old"}
    )
    assert written.json()["path"] == "work/report.txt"
    home = service.post(
        "/files/write", json={**MONDAY, "path": "~/chats/report.txt", "content": "New"}
    )
    assert home.status_code == 404
    elsewhere = service.post(
        "/files/lines", json={**TUESDAY, "folder": "chats/Other", "path": "work/report.txt"}
    )
    assert elsewhere.status_code == 404
    same_task = service.post(
        "/files/lines", json={**MONDAY, "folder": "chats/Monday", "path": "work/report.txt"}
    )
    assert same_task.json()["lines"] == ["Old"]


def test_a_file_uploaded_into_the_uploads_folder_is_read_from_another_chat_and_never_replaced(
    service: TestClient,
) -> None:
    monday = {**MONDAY, "folder": "chats/Lead list"}
    tuesday = {**TUESDAY, "folder": "chats/Refresh"}

    def upload(content: bytes):
        return service.post(
            "/files/upload",
            json={
                **monday,
                "path": "~/uploads/prices.csv",
                "content_base64": base64.b64encode(content).decode(),
                "offset": 0,
                "end": True,
            },
        )

    first = upload(b"Team,4200")
    assert first.json()["path"] == "~/uploads/prices.csv"
    again = upload(b"Team,9999")
    assert again.status_code == 409
    assert "already there" in again.json()["error"]

    read = service.post("/files/lines", json={**tuesday, "path": "~/uploads/prices.csv"})
    assert read.json()["lines"] == ["Team,4200"]


def test_a_deleted_chats_files_stay_in_the_home_folder_and_its_browser_profile_goes(
    service: TestClient, data_dir: Path
) -> None:
    owner = {**MONDAY, "epoch": 1}
    monday = {**owner, "folder": "chats/Lead list"}
    tuesday = {**TUESDAY, "folder": "chats/Refresh"}
    assert service.post("/tasks/claim", json=owner).status_code == 200
    service.post("/files/write", json={**monday, "path": "leads.csv", "content": "Acme"})
    service.post("/files/write", json={**monday, "path": "~/notes.txt", "content": "Call Acme"})
    task_root = data_dir / "tasks" / hashlib.sha256(b"monday-task").hexdigest()
    (task_root / "browser-profile").mkdir(parents=True)
    (task_root / "browser-profile" / "Cookies").write_text("signed in")

    assert service.post("/tasks/delete", json=owner).status_code == 200

    leads = service.post("/files/lines", json={**tuesday, "path": "~/chats/Lead list/leads.csv"})
    notes = service.post("/files/lines", json={**tuesday, "path": "~/notes.txt"})
    assert (leads.json()["lines"], notes.json()["lines"]) == (["Acme"], ["Call Acme"])
    assert not (task_root / "browser-profile").exists()


def test_a_deleted_file_goes_to_the_trash_and_is_gone_from_the_home_folder(
    service: TestClient, data_dir: Path
) -> None:
    monday = {**MONDAY, "folder": "chats/Lead list"}
    service.post("/files/write", json={**monday, "path": "leads.csv", "content": "Acme"})

    deleted = service.post("/files/delete", json={**monday, "path": "leads.csv"})

    assert deleted.status_code == 200
    assert deleted.json()["path"] == "~/chats/Lead list/leads.csv"
    gone = service.post("/files/lines", json={**monday, "path": "leads.csv"})
    assert gone.status_code == 404
    trashed = list((data_dir / "trash").rglob("leads.csv"))
    assert [path.read_text() for path in trashed] == ["Acme"]
    again = service.post("/files/delete", json={**monday, "path": "leads.csv"})
    assert again.status_code == 404


def test_a_folder_on_another_disk_than_the_trash_is_deleted_by_a_copy(
    service: TestClient, data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An old task's work folder is on the size-capped disk (`infra/cloud-computer/
    project_storage.py`), so a rename from it into the trash fails and it is copied, then
    removed."""
    old = data_dir / "tasks" / hashlib.sha256(b"monday-task").hexdigest() / "work" / "q3"
    (old / "notes").mkdir(parents=True)
    (old / "leads.csv").write_text("Acme")
    (old / "notes" / "call.md").write_text("Call")
    (old / "linked").symlink_to("/etc/hosts")
    rename = os.rename

    def across_disks(*args: object, **kwargs: object) -> None:
        if "src_dir_fd" in kwargs:
            raise OSError(errno.EXDEV, "Invalid cross-device link")
        rename(*args, **kwargs)  # pyright: ignore[reportArgumentType] - the stand-in passes rename's own arguments through

    monkeypatch.setattr(os, "rename", across_disks)
    deleted = service.post("/files/delete", json={**MONDAY, "path": "work/q3"})

    assert deleted.status_code == 200, deleted.text
    assert not old.exists()
    [entry] = (data_dir / "trash").iterdir()
    trashed = entry / "work" / "q3"
    assert (trashed / "leads.csv").read_text() == "Acme"
    assert (trashed / "notes" / "call.md").read_text() == "Call"
    assert os.readlink(trashed / "linked") == "/etc/hosts"


def test_a_folder_holding_a_pipe_on_another_disk_than_the_trash_is_refused_whole(
    service: TestClient, data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A pipe can't be copied, so the delete is refused before anything is copied or removed,
    rather than stopping halfway with part of the folder in the trash."""
    old = data_dir / "tasks" / hashlib.sha256(b"monday-task").hexdigest() / "work" / "q3"
    (old / "notes").mkdir(parents=True)
    (old / "a.csv").write_text("Acme")
    (old / "z.csv").write_text("Globex")
    os.mkfifo(old / "notes" / "pipe")
    rename = os.rename

    def across_disks(*args: object, **kwargs: object) -> None:
        if "src_dir_fd" in kwargs:
            raise OSError(errno.EXDEV, "Invalid cross-device link")
        rename(*args, **kwargs)  # pyright: ignore[reportArgumentType] - the stand-in passes rename's own arguments through

    monkeypatch.setattr(os, "rename", across_disks)
    deleted = service.post("/files/delete", json={**MONDAY, "path": "work/q3"})

    assert deleted.status_code == 400, deleted.text
    assert "notes/pipe" in deleted.json()["error"]
    assert sorted(p.name for p in old.rglob("*")) == ["a.csv", "notes", "pipe", "z.csv"]
    assert [p for p in (data_dir / "trash").rglob("*") if not p.is_dir()] == []


def test_an_original_that_cant_all_be_removed_after_its_copy_reached_the_trash_is_named(
    service: TestClient, data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The whole copy is in the trash, so the user is told it was moved there and which part of
    the original stayed, not that the delete failed."""
    old = data_dir / "tasks" / hashlib.sha256(b"monday-task").hexdigest() / "work" / "q3"
    (old / "notes").mkdir(parents=True)
    (old / "leads.csv").write_text("Acme")
    (old / "notes" / "call.md").write_text("Call")
    rename, unlink = os.rename, os.unlink

    def across_disks(*args: object, **kwargs: object) -> None:
        if "src_dir_fd" in kwargs:
            raise OSError(errno.EXDEV, "Invalid cross-device link")
        rename(*args, **kwargs)  # pyright: ignore[reportArgumentType] - the stand-in passes rename's own arguments through

    def stuck(path: str, *args: object, **kwargs: object) -> None:
        if path == "call.md":
            raise OSError(errno.EIO, "Input/output error")
        unlink(path, *args, **kwargs)

    monkeypatch.setattr(os, "rename", across_disks)
    monkeypatch.setattr(os, "unlink", stuck)
    deleted = service.post("/files/delete", json={**MONDAY, "path": "work/q3"})

    assert deleted.status_code == 400, deleted.text
    error = deleted.json()["error"]
    assert "moved to the trash" in error
    assert "work/q3/notes/call.md" in error
    assert "couldn't be deleted" not in error
    [entry] = (data_dir / "trash").iterdir()
    assert (entry / "work" / "q3" / "notes" / "call.md").read_text() == "Call"
    assert (entry / "work" / "q3" / "leads.csv").read_text() == "Acme"
    assert (old / "notes" / "call.md").read_text() == "Call"


def test_a_file_in_the_trash_longer_than_30_days_is_emptied(data_dir: Path) -> None:
    monday = {**MONDAY, "folder": "chats/Lead list"}
    with service_on(data_dir) as service:
        for name in ("old.csv", "recent.csv"):
            service.post("/files/write", json={**monday, "path": name, "content": "Acme"})
            service.post("/files/delete", json={**monday, "path": name})
    day = 24 * 60 * 60
    for name, age in (("old.csv", 31 * day), ("recent.csv", 29 * day)):
        [entry] = [p for p in (data_dir / "trash").iterdir() if any(p.rglob(name))]
        os.utime(entry, (time.time() - age, time.time() - age))

    with service_on(data_dir):
        left = sorted(path.name for path in (data_dir / "trash").rglob("*.csv"))

    assert left == ["recent.csv"]


@pytest.mark.parametrize(
    ("route", "extra"),
    [
        ("/files/write", {"path": "x.txt", "content": "A", "project_ids": ["a" * 32]}),
        ("/terminal/run", {"command": "true", "write_project": "a" * 32}),
        (
            "/terminal/start",
            {"command_id": "c", "command": "true", "write_project": "a" * 32},
        ),
    ],
)
def test_a_request_naming_a_project_is_refused(
    service: TestClient, route: str, extra: dict[str, object]
) -> None:
    refused = service.post(route, json={**MONDAY, "folder": "chats/Lead list", **extra})

    assert refused.status_code == 422, refused.text


def test_there_is_no_project_route(service: TestClient) -> None:
    deleted = service.post("/projects/delete", json={"project_id": "a" * 32})

    assert deleted.status_code == 404


# The disk's historical name (`storage.py`) and the move list's old Projects (`/home/move-in`).
NOT_A_PROJECT = {"StoragePolicyRequest.project_bytes", "MoveList.projects"}


def _models_in(annotation: object) -> Iterator[type[BaseModel]]:
    if isinstance(annotation, TypeAliasType):
        yield from _models_in(annotation.__value__)
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        yield annotation
    for each in get_args(annotation):
        yield from _models_in(each)


def _fields(model: type[BaseModel], seen: set[type[BaseModel]]) -> Iterator[str]:
    if model in seen:
        return
    seen.add(model)
    for name, field in model.model_fields.items():
        if (named := f"{model.__name__}.{name}") in NOT_A_PROJECT:
            continue  # the move list's Projects are the old ones it moves
        yield named
        for inner in _models_in(field.annotation):
            yield from _fields(inner, seen)


def test_no_route_or_request_field_names_a_project() -> None:
    seen: set[type[BaseModel]] = set()
    fields = {
        field
        for route in ROUTES.values()
        if route.request is not None
        for field in _fields(route.request, seen)
    }

    assert "FileWriteRequest.path" in fields  # nested and inherited fields are walked
    assert sorted(name for name in fields | set(ROUTES) if "project" in name.lower()) == [], (
        "There are no Projects: a request names a task's folder (`folder`, a home-folder path)"
        " instead; an old Project's folder is a folder in the home folder"
    )


# Each bubblewrap option that mounts something, and how many of its arguments follow it.
_MOUNTS = {
    "--bind": 2,
    "--ro-bind": 2,
    "--bind-fd": 2,
    "--ro-bind-data": 2,
    "--tmpfs": 1,
    "--dir": 1,
}


def _mounted(arguments: list[str], data: Path) -> set[str]:
    """Every path a command line mounts, the data folder's own written as `/data`."""
    paths: set[str] = set()
    for at, option in enumerate(arguments):
        for each in arguments[at + 1 : at + 1 + _MOUNTS.get(option, 0)]:
            if each.startswith("/"):
                paths.add(each.replace(str(data), "/data", 1))
    return paths


def test_no_sandbox_mount_names_a_project(data_dir: Path) -> None:
    data_dir.mkdir()
    workspaces = Workspaces(data_dir)
    task = MONDAY["task_id"]
    display = workspaces.task_root(task) / "display"
    display.mkdir(parents=True)
    (display / "Xauthority").touch()
    kept = [(3, name) for name in HOME_FOLDERS]
    in_home = sandbox_arguments(
        InHome(workspaces.home(), workspaces.task_folder("chats/Lead list")),
        "true",
        logins=3,
        home_folders=kept,
        hidden=HOME_FOLDERS,
    )
    old = sandbox_arguments(
        OldFolders(workspaces.folder(task, "work"), workspaces.folder(task, "downloads")), "true"
    )
    with_app, descriptor = app_arguments(
        in_home, workspaces, task, 1, workspaces.task_root(task) / "apps"
    )
    os.close(descriptor)

    mounted = _mounted(with_app, data_dir) | _mounted(old, data_dir)

    assert "/data/home" in mounted  # the walk sees the home folder's mount
    projects = [p for p in mounted if "project" in p.lower() and p != "/data/projects"]
    assert sorted(projects) == [], (
        "There are no Projects: a command's sandbox (terminal_sandbox.py) mounts the home folder"
        " and its task's folders, never a Project's (/data/projects, the disk's name, passes)"
    )
