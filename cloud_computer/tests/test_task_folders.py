"""Where a task works in the home folder: a chat's or routine's task folder, an old Project's moved
folder at the top of the home folder that a routine took over, or `~`, the home folder itself,
for a background task; and a new task's `work/` is a folder in its task folder like any other,
never a private one deleted with the task. Spec: `.scratch/home-folder/spec.md`."""

import asyncio
import hashlib
import stat
from pathlib import Path
from typing import NoReturn

import pytest
from fastapi.testclient import TestClient

from cloud_computer import terminal
from cloud_computer.files import FileRefusal
from cloud_computer.terminal import LocalTerminal

MONDAY = {"session_id": "monday", "trigger": "chat", "task_id": "monday-task"}
TUESDAY = {"session_id": "tuesday", "trigger": "chat", "task_id": "tuesday-task"}
NIGHTLY = {"session_id": "nightly", "trigger": "job", "task_id": "nightly-task"}


def _claimed(service: TestClient, task: dict[str, str]) -> dict[str, object]:
    """`task`, claimed for its first execution, as its requests then name it."""
    claimed: dict[str, object] = {**task, "epoch": 1}
    assert service.post("/tasks/claim", json=claimed).status_code == 200
    return claimed


def test_a_new_tasks_work_folder_is_in_its_task_folder_and_outlives_the_task(
    service: TestClient, data_dir: Path
) -> None:
    owner = _claimed(service, MONDAY)
    monday = {**owner, "folder": "chats/Lead list"}
    tuesday = {**TUESDAY, "folder": "chats/Refresh"}

    written = service.post(
        "/files/write", json={**monday, "path": "work/leads.csv", "content": "Acme"}
    )
    assert written.json()["path"] == "~/chats/Lead list/work/leads.csv"
    assert service.post("/tasks/delete", json=owner).status_code == 200

    read = service.post(
        "/files/lines", json={**tuesday, "path": "~/chats/Lead list/work/leads.csv"}
    )
    assert read.json()["lines"] == ["Acme"]
    task_root = data_dir / "tasks" / hashlib.sha256(b"monday-task").hexdigest()
    assert not (task_root / "work").exists()


def test_a_task_working_in_the_home_folder_itself_starts_at_its_top(
    service: TestClient, data_dir: Path
) -> None:
    background = {**NIGHTLY, "folder": "~"}

    written = service.post("/files/write", json={**background, "path": "digest.md", "content": "A"})
    ran = service.post("/terminal/run", json={**background, "command": "pwd", "timeout": 30})

    assert written.json()["path"] == "~/digest.md"
    assert ran.json()["output"] == f"{(data_dir / 'home').resolve()}\n"
    found = service.post("/files/search", json={**background, "path": ".", "pattern": "A"})
    assert found.json()["files"] == ["~/digest.md"]


def test_a_routine_in_an_old_projects_moved_folder_starts_there(
    service: TestClient, data_dir: Path
) -> None:
    routine = {**NIGHTLY, "folder": "Acme renewal"}
    chat = {**MONDAY, "folder": "chats/Lead list"}

    written = service.post("/files/write", json={**routine, "path": "plan.md", "content": "Call"})
    ran = service.post("/terminal/run", json={**routine, "command": "pwd", "timeout": 30})

    assert written.json()["path"] == "~/Acme renewal/plan.md"
    assert ran.json()["output"] == f"{(data_dir / 'home' / 'Acme renewal').resolve()}\n"
    read = service.post("/files/lines", json={**chat, "path": "~/Acme renewal/plan.md"})
    assert read.json()["lines"] == ["Call"]


@pytest.mark.parametrize(
    ("holder", "named"),
    [
        ("~", "a background task. Read it, wait until that task is done"),
        (
            "Acme renewal",
            "the routine working in ~/Acme renewal/. Read it, wait until that routine",
        ),
    ],
)
def test_a_held_file_names_the_background_task_or_routine_holding_it(
    service: TestClient, holder: str, named: str
) -> None:
    nightly = {**_claimed(service, NIGHTLY), "folder": holder}
    tuesday = {**_claimed(service, TUESDAY), "folder": "chats/Refresh"}
    service.post("/files/write", json={**nightly, "path": "~/x.md", "content": "A"})
    service.post("/files/lines", json={**tuesday, "path": "~/x.md"})

    refused = service.post("/files/write", json={**tuesday, "path": "~/x.md", "content": "B"})

    assert refused.status_code == 409
    assert refused.json()["error"].startswith(f"~/x.md is being changed by {named}")


@pytest.mark.parametrize(
    "folder",
    ["downloads", "earlier", "uploads", "chats", "routines", "Acme/plans", "~/Acme", "..", ".", ""],
)
def test_a_home_folders_own_folder_or_a_deeper_or_climbing_one_is_no_task_folder(
    service: TestClient, folder: str
) -> None:
    refused = service.post(
        "/files/write", json={**MONDAY, "folder": folder, "path": "x.txt", "content": "A"}
    )

    assert refused.status_code == 422


def test_a_task_folder_through_a_link_a_command_planted_is_refused(
    service: TestClient, data_dir: Path
) -> None:
    """A command can replace `~/routines` with a link; the service makes nothing through it."""
    routines = data_dir / "home" / "routines"
    if routines.exists():
        routines.rmdir()
    elsewhere = data_dir / "elsewhere"
    elsewhere.mkdir()
    routines.symlink_to(elsewhere, target_is_directory=True)

    refused = service.post(
        "/files/write",
        json={**NIGHTLY, "folder": "routines/Nightly", "path": "run.log", "content": "Ran"},
    )

    assert refused.status_code in (400, 404), refused.text
    assert list(elsewhere.iterdir()) == []


def test_a_task_root_a_command_replaced_with_a_link_is_refused(
    service: TestClient, data_dir: Path
) -> None:
    """Commands can write in `/data/tasks`, so one can leave a link where a task's root would be;
    the service makes nothing through it, though `tasks/` itself may be provisioning's link."""
    elsewhere = data_dir / "elsewhere"
    elsewhere.mkdir()
    digest = hashlib.sha256(NIGHTLY["task_id"].encode()).hexdigest()
    (data_dir / "tasks").mkdir(exist_ok=True)
    (data_dir / "tasks" / digest).symlink_to(elsewhere, target_is_directory=True)

    refused = service.post(
        "/files/write", json={**NIGHTLY, "path": "work/run.log", "content": "Ran"}
    )

    assert refused.status_code in (400, 404), refused.text
    assert list(elsewhere.iterdir()) == []


def test_the_service_alone_reads_and_writes_the_saved_sign_ins_and_password_managers(
    service: TestClient, data_dir: Path
) -> None:
    service.get("/health")

    for store in ("sign-ins", "password-managers"):
        assert stat.S_IMODE((data_dir / store).stat().st_mode) == 0o700


def test_no_command_sees_the_saved_sign_ins_or_the_password_managers_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stores = [str(tmp_path / name) for name in ("sign-ins", "password-managers")]
    for store in stores:
        Path(store).mkdir()
    launched: list[list[str]] = []

    async def launch(arguments: list[str], *_: object, **__: object) -> NoReturn:
        launched.append(arguments)
        raise OSError("Not started in a test.")

    monkeypatch.setattr(terminal, "spawn_registered", launch)
    sandboxed = LocalTerminal(tmp_path / "work", sandbox=True)
    for folder in ("chats/Lead list", None):
        with pytest.raises(OSError):
            asyncio.run(sandboxed.run("monday", "ls", 30, "monday-task", folder=folder))

    homed, legacy = launched
    for store in stores:
        assert _binding(homed, store) is None
        assert _binding(legacy, store) is None
        assert not any(store in argument for argument in [*homed, *legacy])


def _binding(arguments: list[str], path: str) -> str | None:
    """How bubblewrap's `arguments` bind `path` at its own path, if they do."""
    for at in range(len(arguments) - 2):
        if arguments[at + 1 : at + 3] == [path, path]:
            return arguments[at]
    return None


def _opened(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    app: str,
    path: str | None,
    folder: str | None,
) -> list[str]:
    """The command line a native app of `monday-task` would start with on display 100."""
    launched: list[list[str]] = []
    started = asyncio.Event()

    async def launch(arguments: list[str], *_: object, **__: object) -> NoReturn:
        launched.append(arguments)
        started.set()
        raise OSError("Not started in a test.")

    monkeypatch.setattr(terminal, "spawn_registered", launch)
    display = tmp_path / "tasks" / hashlib.sha256(b"monday-task").hexdigest() / "display"
    display.mkdir(parents=True)
    (display / "Xauthority").write_text("cookie")

    async def open_it() -> None:
        sandboxed = LocalTerminal(tmp_path / "work", sandbox=True)
        await sandboxed.open_app("monday", "monday-task", 100, app, path, folder)  # pyright: ignore[reportArgumentType] - the tests pass the Literal's values, and wrong ones, as plain strings
        await asyncio.wait_for(started.wait(), 10)

    asyncio.run(open_it())
    return launched[0]


def test_a_native_app_of_a_task_naming_its_folder_opens_in_the_home_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"

    editor = _opened(tmp_path, monkeypatch, "editor", "~/uploads/leads.csv", "chats/Lead list")

    assert _binding(editor, str(home)) == "--bind"
    assert editor[editor.index("--chdir") + 1] == str(home / "chats" / "Lead list")
    assert editor[-1].endswith(f"mousepad --disable-server {home}/uploads/leads.csv")
    task_root = tmp_path / "tasks" / hashlib.sha256(b"monday-task").hexdigest()
    assert editor[editor.index(str(task_root / "apps")) + 1] == "/run/apps"
    assert not (task_root / "work").exists()


def test_a_native_apps_defaults_are_in_the_task_folder_and_its_settings_with_the_task(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    start = tmp_path / "home" / "chats" / "Lead list"

    editor = _opened(tmp_path, monkeypatch, "editor", None, "chats/Lead list")

    assert editor[-1].endswith(f"mousepad --disable-server '{start}/untitled.txt'")


def test_a_native_apps_office_settings_stay_out_of_the_home_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    writer = _opened(tmp_path, monkeypatch, "document", "report.docx", "chats/Lead list")

    assert "-env:UserInstallation=file:///run/apps/.office-document-private" in writer[-1]
    assert writer[-1].endswith(f"{tmp_path}/home/chats/Lead list/report.docx'")


@pytest.mark.parametrize("path", ["../../../etc/passwd", "/etc/passwd"])
def test_a_native_app_never_opens_a_file_outside_the_home_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    with pytest.raises(FileRefusal):
        _opened(tmp_path, monkeypatch, "editor", path, "chats/Lead list")


def test_a_native_app_of_a_task_naming_no_folder_opens_in_its_old_work_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = _opened(tmp_path, monkeypatch, "files", None, None)

    assert files[files.index("--chdir") + 1] == "/work"
    assert files[-1].endswith("/usr/bin/thunar /work")
    assert "/run/apps" not in files
