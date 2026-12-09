"""The desktop's timings (`desktop.beats`): what happened on the user's computer and when, sent to
the engine to join the Trace of the run it belongs to."""

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from atlas.api.contracts.request_keys import Keyed

# A beat's detail is a short word; an error the desktop logged keeps enough of its stack to read.
MAX_DETAIL = 300
MAX_ERROR_DETAIL = 4_000

# What happened: a Compose press's key held, its capsule showing it working, the press sent, the
# answer shown, the answer typed where the user was (or left on the clipboard), a press that
# failed; and an error the desktop met.
type DesktopBeatKind = Literal[
    "compose.pressed",
    "compose.working",
    "compose.sent",
    "compose.answered",
    "compose.typed",
    "compose.failed",
    "desktop.error",
    "desktop.long_frame",
]


class DesktopBeat(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: DesktopBeatKind
    at: float = Field(description="When, in Unix seconds on the user's computer.")
    session_id: str | None = Field(
        description=(
            "The session it belongs to, once known (a press's, once sent; an error's, the "
            "chat open in the main window then); null for one of none."
        )
    )
    detail: str = Field(
        max_length=MAX_ERROR_DETAIL,
        description=(
            "A short word on it: the app typed into, why it failed; an error's scrubbed "
            "text. Never what the user said."
        ),
    )

    @model_validator(mode="after")
    def _short_but_an_error(self) -> Self:
        if self.kind != "desktop.error" and len(self.detail) > MAX_DETAIL:
            raise ValueError(f"a {self.kind} beat's detail is at most {MAX_DETAIL} characters")
        return self


class DesktopBeatsParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    beats: list[DesktopBeat] = Field(
        max_length=500,
        description="Oldest first; those held while the engine was out of reach come together.",
    )


class DesktopBeatsResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kept: int
