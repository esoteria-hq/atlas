"""What every cloud contract and task-keyed module shares: the strict wire-model base, request
identities, the home folder's names and task folders, and the digest naming a task's old folder."""

import hashlib
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

type Trigger = Literal["chat", "compose", "job", "event"]

# The home folder's name in paths and its own folders, names no top-level task folder takes.
HOME = "~"
CHATS = "chats"
ROUTINES = "routines"
UPLOADS = "uploads"
DOWNLOADS = "downloads"
EARLIER = "earlier"
HOME_FOLDERS = frozenset({CHATS, ROUTINES, UPLOADS, DOWNLOADS, EARLIER})


def task_digest(task_id: str) -> str:
    """The digest naming a task's old folder (`/data/tasks/<digest>`), its lease and its
    processes' group."""
    return hashlib.sha256(task_id.encode()).hexdigest()


def _task_folder(folder: str | None) -> str | None:
    if folder is None or folder == HOME:
        return folder
    kind, slash, name = folder.partition("/")
    if slash:
        named = kind in (CHATS, ROUTINES) and _plain(name)
    else:
        named = kind not in HOME_FOLDERS and _plain(kind)
    if not named:
        raise ValueError(
            "A task folder is ~, chats/<name>, routines/<name> or <name> in the home folder."
        )
    return folder


def _plain(name: str) -> bool:
    return name not in ("", ".", "..") and "/" not in name and "\0" not in name


type TaskFolder = Annotated[
    str | None, Field(min_length=1, max_length=200), AfterValidator(_task_folder)
]
"""A task's task folder relative to the home folder: `chats/<name>`, `routines/<name>`, a
top-level `<name>` (an old Project's moved folder a routine took over) or `~`, the home folder
itself (a background task that is no chat or routine); None for an engine on an older release,
served from the old per-task folders."""


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ControlState(Contract):
    """Who holds the cloud computer's mouse and keyboard, and how many times that has switched.
    Only Take over and Hand back switch it, and a demonstration starting or a recording pausing,
    whose answers carry it (`TeachingCapture.control`, `CaptureResult.control`)."""

    holder: Literal["atlas", "rep"]  # allow-word: rep - the service's stored word
    epoch: int


def _not_shown(shown: bool) -> bool:
    return not shown


class ScreenControl(ControlState):
    """Who holds the task's mouse and keyboard, and on the user's own computer whether its Chrome
    is shown in a window now: left out once the user closed it, and always on a cloud computer."""

    shown: bool = Field(default=False, exclude_if=_not_shown)


class SessionRequest(Contract):
    """Who is asking: the engine's session and what started its run."""

    session_id: str
    trigger: Trigger
    task_id: str | None = Field(default=None, min_length=1, max_length=128)
    epoch: int | None = Field(default=None, ge=0, le=2147483647)
    folder: TaskFolder = None


class BrowserRequest(SessionRequest):
    """A request on the browser, which sessions take turns on."""

    expected_evidence: str | None = None


class Asker(BaseModel):
    """Who is asking, read from any browser request's body (its other fields ignored)."""

    model_config = ConfigDict(extra="ignore")

    session_id: str
    trigger: Trigger
    task_id: str | None = Field(default=None, min_length=1, max_length=128)
    epoch: int | None = Field(default=None, ge=0, le=2147483647)
    folder: TaskFolder = None
