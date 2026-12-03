"""The home folder every task shares and each task's task folder in it, and the old per-task
work and downloads folders: a request naming no task folder (an engine on an older release) is
served from them, and a task that had them still finds them by their old names."""

import logging
import os
import shutil
import time
from collections.abc import Generator
from contextlib import contextmanager, suppress
from pathlib import Path, PurePosixPath

from pydantic import TypeAdapter, ValidationError

from cloud_computer.contracts import FileDeleted, MovedIn, MoveList
from cloud_computer.contracts_base import DOWNLOADS, HOME, TaskFolder, task_digest
from cloud_computer.file_flags import NOFOLLOW
from cloud_computer.file_holds import FileHolds
from cloud_computer.files import FileRefusal, Files, opened_folder
from cloud_computer.moving_in import MovingIn

TRASH_DAYS = 30
# The file in a task's task root naming the task folder it last asked in.
FOLDER = "folder"
_TASK_FOLDER: TypeAdapter[str | None] = TypeAdapter(TaskFolder)


logger = logging.getLogger(__name__)


class Workspaces:
    def __init__(self, data_dir: Path, holds: FileHolds | None = None) -> None:
        self._data = data_dir
        self.holds = holds
        self._files: dict[tuple[str | None, str | None], Files] = {}
        # The task folder each task last asked in, for what the user opens from its dock; kept
        # in its task root too (`FOLDER`), so a restart of the service still knows it.
        self._asked_in: dict[str, str] = {}
        self._moving_in = MovingIn(data_dir, self.home())
        # The moved-in record as last read, by its file's identity when read (`_moved_tasks`).
        self._moved: dict[str, str] = {}
        self._moved_stamp: tuple[int, int] | None = None
        # Legacy API requests have no task identity; their file roots still exist at startup.
        self.files(None)

    def folder(self, task_id: str | None, name: str) -> Path:
        if task_id is None:
            folder = self._data / name
            folder.mkdir(exist_ok=True, mode=0o770)
            return folder
        with self._made_below_tasks(task_id, name):
            return self.task_root(task_id) / name

    def task_root(self, task_id: str | None) -> Path:
        """Where the service keeps a task's own plumbing (its browser, display and download
        records), not made here; the data folder for a request naming no task."""
        if task_id is None:
            return self._data
        return self._data / "tasks" / task_digest(task_id)

    def home(self) -> Path:
        """The home folder, `~`, shared by every task."""
        home = self._data / "home"
        home.mkdir(exist_ok=True, mode=0o770)
        return home

    def task_folder(self, task_folder: str) -> Path:
        """A task folder (checked by the contract), made: `~` is the home folder itself."""
        home = self.home()
        if task_folder == HOME:
            return home
        self._made(PurePosixPath(task_folder).parts)
        return home / task_folder

    def downloads(self) -> tuple[Path, str]:
        """The home folder's downloads folder, where every task's browser saves, and its name."""
        downloads = self.home() / DOWNLOADS
        downloads.mkdir(exist_ok=True, mode=0o770)
        return downloads, f"{HOME}/{DOWNLOADS}"

    def trash(self) -> Path:
        """Where a deleted file goes (`/data/trash`), outside the home folder so no task or
        command reaches it, one entry per delete."""
        trash = self._data / "trash"
        trash.mkdir(exist_ok=True, mode=0o700)
        return trash

    @contextmanager
    def changing(self, task_id: str | None, task_folder: str | None, path: str) -> Generator[None]:
        """A task's change to the file or folder at `path`: in the home folder, refused while
        another running task holds it, and held for this task (`file_holds.py`)."""
        if (
            task_folder is None
            or self.holds is None
            or (found := self.files(task_id, task_folder).in_home(path)) is None
        ):
            yield
            return
        with self.holds.changing(task_id, task_folder, *found):
            yield

    def end_holds(self, task_id: str | None) -> None:
        """`task_id` ended, was stopped or let go of the cloud computer: its holds end."""
        if self.holds is not None:
            self.holds.end(task_id)

    def delete(self, task_id: str | None, task_folder: str | None, path: str) -> FileDeleted:
        """A task's delete: the file moves to the trash rather than going."""
        return self.files(task_id, task_folder).delete(path, self.trash())

    def empty_trash(self) -> None:
        """Remove every trash entry deleted more than `TRASH_DAYS` days ago."""
        oldest = time.time() - TRASH_DAYS * 24 * 60 * 60
        for entry in self.trash().iterdir():
            if entry.lstat().st_mtime < oldest:
                if entry.is_dir() and not entry.is_symlink():
                    shutil.rmtree(entry, ignore_errors=True)
                else:
                    entry.unlink(missing_ok=True)

    def move_left(self) -> None:
        """Try again to move what the move-in left where it was (`moving_in.py`); as the
        service starts, so a retry that fails outright is logged, never stopping the start.
        It runs beside the service (app.py), so sessions may already have read files: what they
        read is let go (the tasks' `Files`) only when the retry carried something, which may have
        moved a task's folders, never on the start that had nothing to carry."""
        try:
            carried = self._moving_in.move_left()
        except Exception:  # tried again on the next start
            logger.exception("moving in what the move-in left failed")
            carried = True
        if carried:
            self._files.clear()

    def move_in(self, moves: MoveList) -> MovedIn:
        """Move the old folders into the home folder, once (`moving_in.py`)."""
        moved = self._moving_in.move(moves)
        self._files.clear()
        return moved

    def files(self, task_id: str | None, task_folder: str | None = None) -> Files:
        """The files a task's request reaches. Given its task folder (checked by the contract),
        the whole home folder, relative paths starting in the task folder; `work/` and
        `downloads/` name the task's old folders when it has them (`old_folders`), otherwise
        `downloads/` names the home folder's downloads folder and `work/` is just a folder in the
        task folder. Given none, only the task's old folders, made when missing."""
        key = (task_id, task_folder)
        self.asked_in(task_id, task_folder)
        if key not in self._files:
            if task_folder is None:
                work, downloads = self._legacy_folders(task_id)
                self._files[key] = Files(downloads, work)
            else:
                old = self.old_folders(task_id)
                work, downloads = old or (None, self.downloads()[0])
                self.task_folder(task_folder)
                self._files[key] = Files(downloads, work, home=self.home(), start=task_folder)
        return self._files[key]

    def asked_in(self, task_id: str | None, task_folder: str | None) -> None:
        """`task_id` made a request naming `task_folder` (checked by the contract)."""
        if task_id is None or task_folder is None or self._asked_in.get(task_id) == task_folder:
            return
        self._asked_in[task_id] = task_folder
        if os.name == "nt":
            # Windows opens no folder to work below it; only Atlas's Chrome runs there, in the
            # user's own folder (file_flags).
            root = self.task_root(task_id)
            root.mkdir(parents=True, exist_ok=True)
            staged = root / f"{FOLDER}.{os.getpid()}"
            staged.write_text(task_folder, encoding="utf-8")
            os.replace(staged, root / FOLDER)
            return
        with self._made_below_tasks(task_id) as root:
            # Its own name per process: the service and the terminal both keep it.
            partial = f"{FOLDER}.{os.getpid()}"
            with suppress(FileNotFoundError):
                os.unlink(partial, dir_fd=root)
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | NOFOLLOW
            with os.fdopen(os.open(partial, flags, 0o660, dir_fd=root), "w") as file:
                file.write(task_folder)
            os.replace(partial, FOLDER, src_dir_fd=root, dst_dir_fd=root)

    def last_task_folder(self, task_id: str) -> str | None:
        """The task folder `task_id` last asked in; None if it never named one."""
        if task_id not in self._asked_in:
            try:
                fd = os.open(self.task_root(task_id) / FOLDER, os.O_RDONLY | NOFOLLOW)
                with os.fdopen(fd) as file:
                    kept = _TASK_FOLDER.validate_python(file.read(256))
            except (OSError, ValidationError):
                return None
            if kept is not None:
                self._asked_in[task_id] = kept
        return self._asked_in.get(task_id)

    def old_folders(self, task_id: str | None) -> tuple[Path, Path] | None:
        """The old work and downloads folders of a task that had them: in `~/earlier/` once moved
        there (`moving_in.py`), else still under `/data/tasks/` while its work folder is there;
        None for a task that never had them, for which nothing is made."""
        if task_id is None:
            return None
        digest = task_digest(task_id)
        if (moved := self._moved_tasks().get(digest)) is not None:
            self._made((*PurePosixPath(moved).parts, DOWNLOADS))
            work = self.home() / moved
            return work, work / DOWNLOADS
        work = self.task_root(task_id) / "work"
        if work.is_symlink() or not work.is_dir():
            return None
        return work, self.folder(task_id, "downloads")

    def _moved_tasks(self) -> dict[str, str]:
        """Where each moved task's work went, read again whenever the record changes: the
        terminal's own `Workspaces` was made before the service moved in."""
        try:
            found = self._moving_in.record.stat()
            stamp = (found.st_ino, found.st_mtime_ns)
        except OSError:
            stamp = None
        if stamp != self._moved_stamp:
            self._moved, self._moved_stamp = self._moving_in.moved_tasks(), stamp
            self._files.clear()
        return self._moved

    def _made(self, parts: tuple[str, ...]) -> None:
        """The folder `parts` below the home folder, made a step at a time without following a
        link, which a command may have left in its place."""
        named = "/".join(parts)
        refused = FileRefusal(f"~/{named} is a link, not a folder, so Atlas doesn't work there.")
        with opened_folder(self.home(), parts, refused, make=True):
            pass

    @contextmanager
    def _made_below_tasks(self, task_id: str, *parts: str) -> Generator[int]:
        """The task root's folder `parts`, made a step at a time without following a link a
        command may have left below `tasks/`; `tasks/` itself may be provisioning's link to the
        size-capped disk, which commands can't replace."""
        tasks = self._data / "tasks"
        tasks.mkdir(exist_ok=True, mode=0o770)
        digest = task_digest(task_id)
        refused = FileRefusal(
            "This task's folder is a link, not a folder, so Atlas doesn't work there."
        )
        with opened_folder(tasks.resolve(), (digest, *parts), refused, make=True) as fd:
            yield fd

    def _legacy_folders(self, task_id: str | None) -> tuple[Path, Path]:
        """A request naming no task folder: the task's old folders, made when it has none."""
        return self.old_folders(task_id) or (
            self.folder(task_id, "work"),
            self.folder(task_id, "downloads"),
        )

    def _drop(self, task_id: str) -> None:
        for key in [key for key in self._files if key[0] == task_id]:
            del self._files[key]

    def forget(self, task_id: str) -> None:
        self._asked_in.pop(task_id, None)
        self._drop(task_id)
        root = self.task_root(task_id)
        if root.is_symlink():
            root.unlink()
        elif root.exists():
            shutil.rmtree(root)

    def forget_terminal_files(self, task_id: str) -> None:
        """After draining commands, their UID removes private app caches before service cleanup."""
        self._drop(task_id)
        root = self.task_root(task_id)
        for name in ("work", "downloads", "apps"):
            folder = root / name
            if folder.is_symlink():
                folder.unlink()
            elif folder.exists():
                shutil.rmtree(folder)
