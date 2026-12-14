"""Coding harness Settings over /ws: inspect available open-source and configured coding harnesses,
pick the default harness and run location, and add, edit or remove custom open-source ACP
harnesses."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.coding_jobs import CodingJobPlace
from atlas.api.contracts.mac_coding_jobs import MacCodingAgent
from atlas.api.contracts.request_keys import Keyed
from atlas.coding_agent_kinds import MAX_HARNESS_ARGS, MAX_HARNESS_STATE_DIRS

type CodingHarnessKind = MacCodingAgent


class CodingHarnessItem(BaseModel):
    """One coding harness Atlas can run for coding jobs."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(
        description="Harness id stored by Atlas (atlas, pi, claude_code, codex, acp:<slug>)."
    )
    slug: str | None = Field(default=None, description="ACP harness slug without the acp: prefix.")
    kind: CodingHarnessKind
    name: str
    summary: str
    command: str
    args: list[str] = Field(default_factory=list[str])
    state_dirs: list[str] = Field(default_factory=list[str])
    model: str | None = None
    place: CodingJobPlace | None = None
    installed: bool | None = Field(
        default=None,
        description="Whether the CLI is installed on the connected computer; null if unchecked.",
    )
    install_hint: str | None = Field(
        default=None,
        description="Optional one-line install command shown when the CLI is not found.",
    )
    builtin: bool
    removable: bool


class CodingHarnessPreset(BaseModel):
    """One quick-fill open-source ACP harness preset shown in Settings."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    command: str
    args: list[str] = Field(default_factory=list[str])
    state_dirs: list[str] = Field(default_factory=list[str])
    description: str
    install_hint: str | None = None
    installed: bool | None = Field(
        default=None,
        description=(
            "Whether the preset CLI is installed on the connected computer; null if unchecked."
        ),
    )


class CodingHarnessesReadParams(BaseModel):
    """Read the coding harnesses available in Settings."""

    model_config = ConfigDict(extra="forbid")


class CodingHarnessesView(BaseModel):
    """Current coding harness settings, installed status, and quick-fill ACP presets."""

    model_config = ConfigDict(extra="forbid")

    default_agent: str
    default_place: CodingJobPlace
    has_cloud_computer: bool
    computer_connected: bool
    computer_name: str | None = None
    harnesses: list[CodingHarnessItem] = Field(default_factory=list[CodingHarnessItem])
    presets: list[CodingHarnessPreset] = Field(default_factory=list[CodingHarnessPreset])


class CodingHarnessSetDefaultParams(Keyed):
    """Choose the default coding harness and optional remembered run location."""

    agent: Annotated[str, Field(min_length=1, max_length=64)]
    place: CodingJobPlace | None = None


class CodingHarnessSaveParams(Keyed):
    """Create or update a custom open-source ACP coding harness."""

    id: Annotated[str, Field(min_length=1, max_length=32)]
    name: Annotated[str, Field(min_length=1, max_length=60)]
    command: Annotated[str, Field(min_length=1, max_length=200)]
    args: list[str] = Field(default_factory=list[str], max_length=MAX_HARNESS_ARGS)
    state_dirs: list[str] = Field(default_factory=list[str], max_length=MAX_HARNESS_STATE_DIRS)
    model: str | None = None


class CodingHarnessRemoveParams(Keyed):
    """Remove a user-configured custom ACP coding harness by slug or acp:<slug>."""

    id: Annotated[str, Field(min_length=1, max_length=64)]


type CodingHarnessMutationKind = Literal["default", "saved", "removed"]
