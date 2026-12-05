"""What chat asks of Commands on the user's Mac over the device line: one command run inside a
sealed box that can read but never change the Mac
(docs/adr/2026-10-23-atlas-runs-read-only-commands-on-the-mac-inside-a-box.md)."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

# A command never runs longer than this.
MOST_SECONDS = 120


class CommandsRunParams(BaseModel):
    """Run `command` with zsh in the box, in a scratch folder of its own that is removed after;
    stopped after `seconds`. Refused as `failed` when the box can't be set up: nothing runs then."""

    model_config = ConfigDict(extra="forbid")

    command: Annotated[str, Field(min_length=1)]
    seconds: Annotated[int, Field(ge=1, le=MOST_SECONDS)]


class CommandsRunResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    output: str = Field(description="What it printed, its output and errors together as they came.")
    exit_code: int | None = Field(description="Its exit code; None when it was stopped.")
    timed_out: bool = Field(description="Stopped because it ran past its seconds.")
    cut: bool = Field(
        description=(
            "It printed more than the Mac sends; `output` is its start and its end, the "
            "middle left out."
        )
    )


# A command that may change the computer runs this long at most in the foreground; a background
# job runs until it ends, is stopped, or Atlas quits.
MOST_SHELL_SECONDS = 600
# How long a check waits for a job's pattern or its end, at most.
MOST_CHECK_SECONDS = 600


class CommandsShellParams(BaseModel):
    """Run `command` as the user, with their own environment: zsh as a login shell on a Mac,
    PowerShell on Windows, in `cwd` (the home folder when None). In the foreground it is stopped
    after `seconds`; with `background` it keeps running as a job (`job_id`) and the answer is what
    it printed in its first `seconds`
    (docs/adr/2026-11-02-atlas-runs-commands-that-change-the-users-computer.md)."""

    model_config = ConfigDict(extra="forbid")

    command: Annotated[str, Field(min_length=1)]
    seconds: Annotated[int, Field(ge=0, le=MOST_SHELL_SECONDS)]
    background: bool = False
    cwd: str | None = None


class CommandsShellResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    output: str
    exit_code: int | None = Field(
        description="None while a background job runs, or when it was stopped."
    )
    timed_out: bool
    cut: bool
    job_id: str | None = Field(
        default=None,
        description=(
            "A background job's id, for commands.check and commands.stop; None in the foreground."
        ),
    )
    running: bool = Field(default=False, description="Whether a background job is still running.")


class CommandsCheckParams(BaseModel):
    """A background job's output so far: waits up to `seconds` for `pattern` (a regular
    expression) to show in its output, or for it to end. Refused as `not_found` for a job this
    computer doesn't have."""

    model_config = ConfigDict(extra="forbid")

    job_id: Annotated[str, Field(min_length=1)]
    seconds: Annotated[int, Field(ge=0, le=MOST_CHECK_SECONDS)]
    pattern: str | None = None


class CommandsJobResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    output: str
    running: bool
    exit_code: int | None
    cut: bool


class CommandsStopParams(BaseModel):
    """Stop a background job and everything it started. Refused as `not_found` for a job this
    computer doesn't have."""

    model_config = ConfigDict(extra="forbid")

    job_id: Annotated[str, Field(min_length=1)]
