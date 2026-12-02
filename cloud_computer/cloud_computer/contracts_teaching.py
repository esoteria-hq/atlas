"""Teach a task's recording on the cloud computer: the request that starts, follows or ends one,
and what the service answers about it (`teaching.py`)."""

from typing import Literal

from pydantic import Field

from cloud_computer.contracts_base import Contract as _Contract
from cloud_computer.contracts_base import ControlState


class TeachingRequest(_Contract):
    id: str = Field(min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9_-]+$")
    task_id: str = Field(min_length=1, max_length=128)
    epoch: int = Field(ge=0)
    seconds: int = Field(default=600, ge=1, le=600)


class TeachingDelete(TeachingRequest):
    """Delete a demonstration and its recording. The user's Discard leaves the task with whoever
    holds it, as Grok Bot's does; `give_back`, the engine's restart dropping one it cut off,
    also gives back the task a demonstration still recording gave the user, as the service's own
    restart does."""

    give_back: bool = False


class TeachingFrame(_Contract):
    at: float = Field(ge=0, le=600)
    jpeg: str = Field(max_length=700000)


class TeachingActivity(_Contract):
    at: float = Field(ge=0, le=600)
    kind: Literal["input"]


class TeachingCapture(_Contract):
    status: Literal["recording", "captured", "cancelled"]
    partial: bool
    detail: str | None
    # No longer sent: teaching records video (`session`), and input is not logged. Kept so an
    # engine reading them still parses.
    frames: list[TeachingFrame] = Field(default_factory=list[TeachingFrame], max_length=40)
    activity: list[TeachingActivity] = Field(
        default_factory=list[TeachingActivity], max_length=2000
    )
    # Where Stop published the recording in the home folder: `~/teach-sessions/<name>`, holding
    # demo.mp4 and session.json (its times and the pages the task's browser was on).
    session: str | None = None
    # Who holds the task now: a demonstration starting gives it to the user, who keeps it until
    # their Hand back.
    control: ControlState | None = None
