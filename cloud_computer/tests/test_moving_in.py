"""Moving in: the engine's move list puts the old per-task, Project and legacy folders into the
home folder once, through the cloud computer's public routes."""

import base64
import errno
import hashlib
import json
import os
import threading
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cloud_computer.moving_in import MoveInterrupted, MovingIn
from cloud_computer.workspaces import Workspaces
from tests.conftest import service_on

MONDAY = "monday-task"
TUESDAY = "tuesday-task"
FORGOTTEN = "a-task-the-engine-no-longer-knows"
MOVE_LIST = {
    "tasks": [
        {"task_id": MONDAY, "name": "Lead list"},
        {"task_id": TUESDAY, "name": "Lead list"},
    ],
    "projects": [
        {"id": "p-acme", "name": "Acme pilot"},
        {"id": "p-nightly", "name": "Nightly"},
        {"id": "p-chats", "name": "chats"},
        {"id": "p-docs", "name": "Documents"},
    ],
}

MOVED = {
    "earlier/Lead list/leads.csv": "Acme",
    "earlier/Lead list/leads (1).csv": "Globex",
    "earlier/Lead list/notes/call.md": "Call",
    "earlier/Lead list/downloads/deck.pdf": "PDF",
    "earlier/Lead list/shared/brief.md": "Brief",
    f"earlier/unnamed-{hashlib.sha256(FORGOTTEN.encode()).hexdigest()[:8]}/draft.txt": "Draft",
    "earlier/before-tasks/before.txt": "Before",
    "earlier/before-tasks/downloads/old.pdf": "Old",
    "earlier/before-tasks/shared/handoff.txt": "Handoff",
    "Acme pilot/plan.md": "Plan",
    "Acme pilot/skills/pilot-notes/SKILL.md": (
        "---\nname: pilot-notes\ndescription: Notes for the pilot\n---\nWrite notes.\n"
    ),
    "Acme pilot/.agents/skills/recap/SKILL.md": "Recap",
    "Acme pilot/.agents/skills/recap/how.md": "How",
    "Nightly/list.csv": "Initech",
    "Documents (1)/brief.md": "Brief",
    "routines/Nightly leads/run.log": "Ran",
    "chats (1)/readme.md": "Readme",
}


def _task(data: Path, task_id: str) -> Path:
    return data / "tasks" / hashlib.sha256(task_id.encode()).hexdigest()


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)


def _old_folders(data: Path) -> None:
    _write(_task(data, MONDAY) / "work" / "leads.csv", "Acme")
    _write(_task(data, MONDAY) / "downloads" / "deck.pdf", "PDF")
    _write(_task(data, MONDAY) / "shared" / "brief.md", "Brief")
    _write(_task(data, MONDAY) / "browser-profile" / "Cookies", "kept")
    _write(_task(data, TUESDAY) / "work" / "leads.csv", "Globex")
    _write(_task(data, TUESDAY) / "work" / "notes" / "call.md", "Call")
    _write(_task(data, FORGOTTEN) / "work" / "draft.txt", "Draft")
    _write(data / "projects" / "p-acme" / "plan.md", "Plan")
    _write(
        data / "projects" / "p-acme" / "skills" / "pilot-notes" / "SKILL.md",
        "---\nname: pilot-notes\ndescription: Notes for the pilot\n---\nWrite notes.\n",
    )
    _write(data / "projects" / "p-acme" / ".agents" / "skills" / "recap" / "SKILL.md", "Recap")
    _write(data / "projects" / "p-acme" / ".agents" / "skills" / "recap" / "how.md", "How")
    _write(data / "projects" / "p-nightly" / "list.csv", "Initech")
    _write(data / "projects" / "p-chats" / "readme.md", "Readme")
    _write(data / "projects" / "p-docs" / "brief.md", "Brief")
    _write(data / "work" / "before.txt", "Before")
    _write(data / "downloads" / "old.pdf", "Old")
    _write(data / "shared" / "handoff.txt", "Handoff")
    _write(data / "home" / "routines" / "Nightly leads" / "run.log", "Ran")


def _home(data: Path) -> dict[str, str]:
    home = data / "home"
    return {
        str(path.relative_to(home)): path.read_text()
        for path in sorted(home.rglob("*"))
        if path.is_file()
    }


def test_the_move_list_puts_each_kind_of_folder_in_its_place(data_dir: Path) -> None:
    _old_folders(data_dir)
    with service_on(data_dir) as service:
        moved = service.post("/home/move-in", json=MOVE_LIST)

    assert moved.status_code == 200
    assert _home(data_dir) == MOVED
    # The listed tasks whose old folders moved, so the engine knows which tasks' work/ moved.
    assert moved.json()["tasks"] == [MONDAY, TUESDAY]
    # Where each Project went, so the engine gives a routine with one Project its folder.
    assert moved.json()["projects"] == {
        "p-acme": "Acme pilot",
        "p-nightly": "Nightly",
        "p-chats": "chats (1)",
        # Named like a Mac folder, it would make the Mac's ~/Documents read as this computer's.
        "p-docs": "Documents (1)",
    }
    monday = _task(data_dir, MONDAY)
    assert sorted(p.name for p in monday.iterdir()) == ["browser-profile"]
    assert not (data_dir / "projects" / "p-acme").exists()
    skills = sorted(
        sorted(
            (name, base64.b64decode(content).decode()) for name, content in skill["files"].items()
        )
        for skill in moved.json()["skills"]
    )
    assert skills == [
        [
            (
                "SKILL.md",
                "---\nname: pilot-notes\ndescription: Notes for the pilot\n---\nWrite notes.\n",
            )
        ],
        [("SKILL.md", "Recap"), ("how.md", "How")],
    ]


def test_move_in_preserves_user_files_named_like_staging_files_on_another_disk(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write(_task(data_dir, MONDAY) / "work" / ".moving-notes.txt", "Chat notes")
    _write(data_dir / "projects" / "p-acme" / ".moving-budget.csv", "Project budget")
    _write(data_dir / "projects" / "p-acme" / "budget.csv", "Budget")
    rename = os.rename

    def across_disks(source: str | Path, target: str | Path) -> None:
        if "/projects/" in str(source):
            raise OSError(errno.EXDEV, "Invalid cross-device link")
        rename(source, target)

    monkeypatch.setattr(os, "rename", across_disks)

    with service_on(data_dir) as service:
        moved = service.post("/home/move-in", json=MOVE_LIST)

    assert moved.status_code == 200, moved.text
    assert _home(data_dir) == {
        "earlier/Lead list/.moving-notes.txt": "Chat notes",
        "Acme pilot/.moving-budget.csv": "Project budget",
        "Acme pilot/budget.csv": "Budget",
    }


def test_a_second_move_list_changes_nothing_and_answers_the_same(data_dir: Path) -> None:
    _old_folders(data_dir)
    with service_on(data_dir) as service:
        first = service.post("/home/move-in", json=MOVE_LIST)
        before = _home(data_dir)
        _write(_task(data_dir, "a-new-task") / "work" / "new.txt", "New")
        new_task = {"task_id": "a-new-task", "name": "New"}
        again = {**MOVE_LIST, "tasks": [*MOVE_LIST["tasks"], new_task]}
        second = service.post("/home/move-in", json=again)

    assert second.status_code == 200
    assert second.json() == first.json()
    assert _home(data_dir) == before
    assert (_task(data_dir, "a-new-task") / "work" / "new.txt").read_text() == "New"


def test_an_interrupted_move_finishes_on_the_next_move_list(data_dir: Path) -> None:
    _old_folders(data_dir)
    interrupted = MovingIn(data_dir, data_dir / "home")
    interrupted.interrupt_after = 3
    with pytest.raises(MoveInterrupted):
        interrupted.move(MOVE_LIST)
    assert not (data_dir / "moved-in.json").exists()

    with service_on(data_dir) as service:
        finished = service.post("/home/move-in", json={"tasks": [], "projects": []})

    assert finished.status_code == 200
    assert _home(data_dir) == MOVED


def test_an_old_work_path_from_a_moved_task_opens_its_moved_file(data_dir: Path) -> None:
    _old_folders(data_dir)
    with service_on(data_dir) as service:
        service.post("/home/move-in", json=MOVE_LIST)
        old = {"session_id": "monday", "trigger": "chat", "task_id": MONDAY}
        legacy = service.post("/files/lines", json={**old, "path": "work/leads.csv"})
        homed = service.post(
            "/files/lines", json={**old, "folder": "chats/Lead list", "path": "work/leads.csv"}
        )
        download = service.post(
            "/files/read", json={"task_id": MONDAY, "path": "downloads/deck.pdf"}
        )

    assert legacy.json()["lines"] == ["Acme"]
    assert homed.json()["lines"] == ["Acme"]
    assert download.content == b"PDF"


def test_a_move_list_naming_a_folder_outside_the_home_folder_is_refused(
    service: TestClient,
) -> None:
    for wrong in (
        {"tasks": [{"task_id": MONDAY, "name": "../etc"}], "projects": []},
        {"tasks": [], "projects": [{"id": "../tasks", "name": "Acme"}]},
        {"tasks": [], "projects": [{"id": "p", "name": "Acme/pilot"}]},
        {"tasks": [], "projects": [{"id": "p", "name": ".hidden"}]},
    ):
        assert service.post("/home/move-in", json=wrong).status_code == 422


def test_a_folder_on_another_disk_is_carried_across(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The Project disk is its own file system (`infra/cloud-computer/project_storage.py`), so a
    rename from it into the home folder fails and each file is copied, then removed."""
    _old_folders(data_dir)
    rename = os.rename

    def across_disks(source: str | Path, target: str | Path) -> None:
        if "/projects/" in str(source):
            raise OSError(errno.EXDEV, "Invalid cross-device link")
        rename(source, target)

    monkeypatch.setattr(os, "rename", across_disks)
    with service_on(data_dir) as service:
        assert service.post("/home/move-in", json=MOVE_LIST).status_code == 200

    assert _home(data_dir) == MOVED
    assert sorted(p.name for p in (data_dir / "projects").iterdir()) == []


def _rename_failing(
    broken: Path, error: int = errno.EIO, tries: list[Path] | None = None
) -> Callable[[str | Path, str | Path], None]:
    """`os.rename`, failing with `error` for `broken` (a disk error), each try noted in `tries`."""
    rename = os.rename

    def failing(source: str | Path, target: str | Path) -> None:
        if Path(source) == broken:
            if tries is not None:
                tries.append(broken)
            raise OSError(error, os.strerror(error))
        rename(source, target)

    return failing


@pytest.mark.parametrize("error", [errno.EIO, errno.EINTR])
def test_a_folder_that_fails_to_move_is_left_where_it_is_and_the_rest_moves(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, error: int
) -> None:
    """A disk error on one folder (or a file that vanished, a name too long, a call a signal
    interrupted) leaves it, rather than stopping every move-in there."""
    _old_folders(data_dir)
    broken = _task(data_dir, TUESDAY) / "work" / "notes"
    monkeypatch.setattr(os, "rename", _rename_failing(broken, error))
    with service_on(data_dir) as service:
        moved = service.post("/home/move-in", json=MOVE_LIST)

    assert moved.status_code == 200, moved.text
    assert _home(data_dir) == {
        k: v for k, v in MOVED.items() if k != "earlier/Lead list/notes/call.md"
    }
    assert (broken / "call.md").read_text() == "Call"
    record = json.loads((data_dir / "moved-in.json").read_text())
    assert record["left"] == [str(broken)]


def test_a_folder_a_passing_error_left_moves_when_the_service_next_starts(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The engine sends the move list once, so what a passing error left is tried again at each
    start, and the task's old `work/` path then finds it where the rest of its work went."""
    _old_folders(data_dir)
    broken = _task(data_dir, TUESDAY) / "work" / "notes"
    with monkeypatch.context() as patched:
        patched.setattr(os, "rename", _rename_failing(broken))
        with service_on(data_dir) as service:
            assert service.post("/home/move-in", json=MOVE_LIST).status_code == 200

    with service_on(data_dir) as service:
        _retried(data_dir)
        opened = service.post(
            "/files/lines",
            json={
                "session_id": "tuesday",
                "trigger": "chat",
                "task_id": TUESDAY,
                "path": "work/notes/call.md",
            },
        )

    assert opened.json()["lines"] == ["Call"]
    assert _home(data_dir) == MOVED
    assert not (_task(data_dir, TUESDAY) / "work").exists()
    record = json.loads((data_dir / "moved-in.json").read_text())
    assert record["left"] == []


def _retried(data_dir: Path) -> None:
    """Wait for the retry a start runs beside the service to leave nothing behind."""
    for _ in range(200):
        if json.loads((data_dir / "moved-in.json").read_text())["left"] == []:
            return
        time.sleep(0.01)
    raise AssertionError("What the move-in left wasn't moved.")


def test_the_retry_of_what_the_move_in_left_doesnt_hold_up_the_start(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A big folder left behind can take minutes to carry across disks; the service answers
    meanwhile, so a wake isn't held up by it."""
    going, release, returned = threading.Event(), threading.Event(), threading.Event()

    def slow(_: MovingIn) -> None:
        going.set()
        release.wait(5)
        returned.set()

    monkeypatch.setattr(MovingIn, "move_left", slow)

    with service_on(data_dir) as service:
        assert going.wait(5)
        answered = service.post("/home/move-in", json=MOVE_LIST).status_code
        still_retrying = not returned.is_set()
        release.set()

    assert (answered, still_retrying) == (200, True)


def test_what_keeps_failing_is_tried_at_three_starts_and_then_left(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An entry that fails every time (a damaged file) isn't carried at every start forever."""
    _old_folders(data_dir)
    broken = _task(data_dir, TUESDAY) / "work" / "notes"
    tries: list[Path] = []
    monkeypatch.setattr(os, "rename", _rename_failing(broken, tries=tries))
    moving_in = MovingIn(data_dir, data_dir / "home")
    moving_in.move(MOVE_LIST)
    for _ in range(5):
        MovingIn(data_dir, data_dir / "home").move_left()

    record = json.loads((data_dir / "moved-in.json").read_text())
    assert len(tries) == 1 + 3
    assert record["left"] == [str(broken)]


def test_a_record_naming_nothing_left_starts_the_service_unchanged(data_dir: Path) -> None:
    _old_folders(data_dir)
    MovingIn(data_dir, data_dir / "home").move(MOVE_LIST)
    record = json.loads((data_dir / "moved-in.json").read_text())
    del record["left"]
    (data_dir / "moved-in.json").write_text(json.dumps(record))

    with service_on(data_dir) as service:
        assert service.post("/home/move-in", json=MOVE_LIST).status_code == 200

    assert _home(data_dir) == MOVED


def test_a_retry_that_fails_outright_still_lets_the_service_start(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(_: MovingIn) -> None:
        raise RuntimeError("The record can't be followed.")

    monkeypatch.setattr(MovingIn, "move_left", broken)

    with service_on(data_dir) as service:
        assert service.post("/home/move-in", json=MOVE_LIST).status_code == 200


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads every file")
def test_a_folder_the_service_cant_read_is_left_where_it_is_and_the_rest_moves(
    data_dir: Path,
) -> None:
    """A command's private folder (its user's, mode 0700) can't be read by the service."""
    _old_folders(data_dir)
    _write(_task(data_dir, MONDAY) / "work" / "private" / "mine.txt", "Mine")
    private = _task(data_dir, TUESDAY) / "work" / "private"
    _write(private / "theirs.txt", "Theirs")
    private.chmod(0o000)
    try:
        with service_on(data_dir) as service:
            moved = service.post("/home/move-in", json=MOVE_LIST)
            again = service.post("/home/move-in", json=MOVE_LIST)
    finally:
        private.chmod(0o700)

    assert (moved.status_code, again.status_code) == (200, 200)
    assert _home(data_dir) == {**MOVED, "earlier/Lead list/private/mine.txt": "Mine"}
    assert (private / "theirs.txt").read_text() == "Theirs"
    record = json.loads((data_dir / "moved-in.json").read_text())
    assert record["left"] == [str(private)]


def test_the_old_folders_the_provisioner_linked_to_the_capped_disk_move_and_the_links_stay(
    data_dir: Path,
) -> None:
    """Provisioning moves `/data/work` and `/data/downloads` onto the size-capped disk and
    leaves links to them (`infra/cloud-computer/project_storage.py`)."""
    profile = data_dir.resolve() / "projects" / ".profile"
    _write(profile / "work" / "before.txt", "Before")
    _write(profile / "downloads" / "old.pdf", "Old")
    (data_dir / "work").symlink_to(profile / "work", target_is_directory=True)
    (data_dir / "downloads").symlink_to(profile / "downloads", target_is_directory=True)
    _write(data_dir / "elsewhere" / "secret.txt", "Secret")
    (data_dir / "shared").symlink_to(data_dir / "elsewhere", target_is_directory=True)

    with service_on(data_dir) as service:
        assert service.post("/home/move-in", json=MOVE_LIST).status_code == 200

    assert _home(data_dir) == {
        "earlier/before-tasks/before.txt": "Before",
        "earlier/before-tasks/downloads/old.pdf": "Old",
    }
    assert (data_dir / "work").is_symlink() and (data_dir / "downloads").is_symlink()
    assert list((profile / "work").iterdir()) == []
    assert (data_dir / "elsewhere" / "secret.txt").read_text() == "Secret"


def test_an_old_task_with_nothing_to_move_keeps_its_downloads_in_the_home_folder(
    data_dir: Path,
) -> None:
    """A chat that only browsed had no work, downloads or shared folder to move."""
    _old_folders(data_dir)
    browsing = "a-browsing-task"
    _write(_task(data_dir, browsing) / "browser-profile" / "Cookies", "kept")
    moves = {**MOVE_LIST, "tasks": [*MOVE_LIST["tasks"], {"task_id": browsing, "name": "Browse"}]}
    with service_on(data_dir) as service:
        assert service.post("/home/move-in", json=moves).status_code == 200
        written = service.post(
            "/files/write",
            json={
                "session_id": "browse",
                "trigger": "chat",
                "task_id": browsing,
                "folder": "chats/Browse",
                "path": "downloads/page.txt",
                "content": "Page",
            },
        )

    assert written.status_code == 200
    assert (data_dir / "home" / "downloads" / "page.txt").read_text() == "Page"
    assert not (data_dir / "home" / "earlier" / "Browse").exists()
    record = json.loads((data_dir / "moved-in.json").read_text())
    assert hashlib.sha256(browsing.encode()).hexdigest() not in record["tasks"]


def test_the_terminal_sees_the_move_the_service_recorded_after_it_started(data_dir: Path) -> None:
    """The terminal runs as its own user with its own `Workspaces`: it reads the record, which
    its group may read, whenever the record changes."""
    _old_folders(data_dir)
    terminal = Workspaces(data_dir)
    assert terminal.old_folders(MONDAY) == (
        _task(data_dir, MONDAY) / "work",
        _task(data_dir, MONDAY) / "downloads",
    )

    MovingIn(data_dir, data_dir / "home").move(MOVE_LIST)

    moved = data_dir / "home" / "earlier" / "Lead list"
    assert terminal.old_folders(MONDAY) == (moved, moved / "downloads")
    assert (data_dir / "moved-in.json").stat().st_mode & 0o777 == 0o640


def test_a_starts_retry_that_moves_nothing_keeps_what_each_session_read(data_dir: Path) -> None:
    """The service starts its move-in retry beside it, never awaited (app.py), so on a slow start
    the retry ends after a session's first reads. Ending with nothing moved, it kept nothing of
    them: the session's patch didn't count as its own write, and its write over the file it had
    just read was refused (CI's cloud-computer service (3/3), run 44965777914: 409)."""
    (data_dir / "home").mkdir(parents=True)
    workspaces = Workspaces(data_dir)
    (workspaces.folder(MONDAY, "work") / "draft.md").write_text("v1")
    workspaces.files(MONDAY).lines("s1", "work/draft.md", 1, 100)

    workspaces.move_left()
    workspaces.files(MONDAY).patch("s1", "work/draft.md", "v1", "v2")
    written = workspaces.files(MONDAY).write("s1", "work/draft.md", "v3")

    assert written.bytes == 2
    assert (workspaces.folder(MONDAY, "work") / "draft.md").read_text() == "v3"
