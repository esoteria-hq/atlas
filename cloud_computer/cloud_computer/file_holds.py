"""One writer per file in the home folder: a task changing a file there (writing, editing,
uploading or deleting it) takes a hold on it, and while another running task holds it the change
is refused, naming that task's chat or routine. Reading is never refused.

A hold counts only while its task is running (`running`: its execution lease is live) and its
last use of the computer was less than `idle` ago, the time an idle task browser is closed after
(`idle_closing.py`); it ends at once when its task is stopped, deleted or lets go of the cloud
computer (`end`). Holds live in memory: the service stops on quiesce, which stops every
execution and so would end every hold. Commands in the terminal take no holds.
"""

import threading
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass

from cloud_computer.contracts_base import CHATS, HOME
from cloud_computer.files import Conflict


@dataclass
class _Hold:
    task_id: str
    task_folder: str


@dataclass
class _Activity:
    used: float
    requests: int = 0


class FileHolds:
    def __init__(
        self, running: Callable[[str], bool], clock: Callable[[], float], idle: float
    ) -> None:
        self._running = running
        self._clock = clock
        self._idle = idle
        self._holds: dict[tuple[str, ...], _Hold] = {}
        self._activity: dict[str, _Activity] = {}
        self._lock = threading.Lock()

    def tasks(self) -> set[str]:
        """The tasks whose holds still need their activity checked."""
        with self._lock:
            return {hold.task_id for hold in self._holds.values()}

    def used(self, task_id: str) -> None:
        """A task's background command is still running, so its held files aren't idle."""
        with self._lock:
            if (activity := self._activity.get(task_id)) is not None:
                activity.used = self._clock()

    @contextmanager
    def using(self, task_id: str | None) -> Generator[None]:
        """A task uses the computer; its holds stay live throughout the request, and its idle
        interval starts when the last request finishes. Lease heartbeats aren't use."""
        if task_id is None:
            yield
            return
        with self._lock:
            activity = self._activity.setdefault(task_id, _Activity(self._clock()))
            activity.used = self._clock()
            activity.requests += 1
        try:
            yield
        finally:
            with self._lock:
                activity.requests -= 1
                activity.used = self._clock()
                self._trim(task_id)

    @contextmanager
    def changing(
        self, task_id: str | None, task_folder: str, file: tuple[str, ...], named: str
    ) -> Generator[None]:
        """`task_id` changes the home folder's `file` (its parts below `~`, or a folder's, all of
        whose files it then changes): refused with Conflict while another running task holds
        `file`, a file below it or a folder above it; otherwise this task holds `file` from now,
        unless the change fails before it held it."""
        with self._lock:
            now = self._clock()
            for held, hold in list(self._holds.items()):
                if not self._live(hold, now):
                    del self._holds[held]
                    self._trim(hold.task_id)
                elif hold.task_id != task_id and _nested(held, file):
                    raise Conflict(
                        f"{named} is being changed by {_who(hold.task_folder)}. Read it, wait "
                        f"until that {_kind(hold.task_folder)} is done, or write a copy under "
                        "another name."
                    )
            taken = None if task_id is None else _Hold(task_id, task_folder)
            kept = self._holds.get(file)
            if taken is not None:
                self._activity.setdefault(taken.task_id, _Activity(now)).used = now
                self._holds[file] = taken
        try:
            yield
        except BaseException:
            with self._lock:
                if kept is None and taken is not None and self._holds.get(file) is taken:
                    del self._holds[file]
                    self._trim(taken.task_id)
            raise

    def end(self, task_id: str | None) -> None:
        """`task_id` ended, was stopped or let go of the cloud computer: its holds end."""
        with self._lock:
            for held in [held for held, hold in self._holds.items() if hold.task_id == task_id]:
                del self._holds[held]
            if task_id is not None:
                self._trim(task_id)

    def _trim(self, task_id: str) -> None:
        activity = self._activity.get(task_id)
        if (
            activity is not None
            and not activity.requests
            and not any(hold.task_id == task_id for hold in self._holds.values())
        ):
            del self._activity[task_id]

    def _live(self, hold: _Hold, now: float) -> bool:
        activity = self._activity[hold.task_id]
        return (activity.requests > 0 or now - activity.used < self._idle) and self._running(
            hold.task_id
        )


def _nested(held: tuple[str, ...], file: tuple[str, ...]) -> bool:
    """`held` is `file`, below it or a folder above it."""
    shorter = min(len(held), len(file))
    return held[:shorter] == file[:shorter]


def _kind(task_folder: str) -> str:
    """What works in `task_folder`: a background task at the top of the home folder, a routine
    in its own folder or in an old Project's moved folder it took over, otherwise a chat."""
    if task_folder == HOME:
        return "task"
    kind, slash, _ = task_folder.partition("/")
    return "chat" if slash and kind == CHATS else "routine"


def _who(task_folder: str) -> str:
    if task_folder == HOME:
        return "a background task"
    kind, slash, name = task_folder.partition("/")
    if not slash:
        return f"the routine working in {HOME}/{kind}/"
    return f"the {_kind(task_folder)} '{name}'"
