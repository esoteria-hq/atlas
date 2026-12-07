"""GET /health: the running release, and whether each of the engine's background loops is going."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# Going; waiting to start again after it failed or ended; or no pass finished for too long.
type LoopState = Literal["running", "restarting", "stalled"]


# How a loop last stopped when it should have gone on: it raised an error, returned, or was
# cancelled by something other than the engine stopping it (a cancelled call deep inside it).
type LoopFailureHow = Literal["raised", "returned", "cancelled"]


class LoopFailure(BaseModel):
    model_config = ConfigDict(extra="forbid")

    how: LoopFailureHow
    error: str | None = Field(
        default=None,
        description=(
            "The type of the error it raised; null unless it raised. The log has the rest."
        ),
    )


class LoopHealth(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    state: LoopState
    restarts: int = Field(
        description="How many times it was started again since the engine started."
    )
    failure: LoopFailure | None = Field(
        default=None, description="How it last stopped; null until it does."
    )


class Health(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ok: bool
    version: str

    build: str | None = None
    loops: list[LoopHealth] = []
    computer: str | None = Field(
        default=None,
        description=(
            "The name of the computer the engine runs on, as its user knows it (a Mac's "
            "own name, else its host name), for the app's Settings › Where Atlas runs."
        ),
    )
