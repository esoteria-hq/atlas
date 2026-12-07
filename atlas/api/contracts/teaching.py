"""Teach a task: recording a demonstration on the cloud computer, which Atlas then learns from in
the chat (`docs/specs/2026-11-03-teach-a-task.md`)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed

# recording: the task's screen is being recorded. captured: the recording ended by itself (its
# ten minutes, a restart, a task change) and waits for Stop recording or Discard recording.
# learning: Stop posted the chat message and Atlas is learning from the video there.
type TeachingState = Literal["recording", "captured", "learning", "cancelled", "failed"]


class TeachingParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9_-]+$")


class TeachingChangeParams(Keyed, TeachingParams):
    """TeachingParams for a method that changes something: with its request key."""


class TeachingStartParams(Keyed, TeachingParams):
    session_id: str = Field(min_length=1, max_length=128)
    goal: str = Field(
        default="",
        max_length=4000,
        description="What the user said they will show, if anything; Teach a task asks nothing.",
    )


class TeachingView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    session_id: str
    goal: str
    state: TeachingState
    started_at: float
    deadline: float
    detail: str | None = None
    partial: bool = False


class TeachingListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str | None = None


class TeachingListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    demonstrations: list[TeachingView]
