"""Canvases as the side pane shows them, with the values of their live sources and the pictures
they hold."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.events import JsonValue
from atlas.api.contracts.registry_types import MethodContract
from atlas.api.contracts.request_keys import Keyed
from atlas.api.contracts.version_diff import VersionDiffResult

type CanvasSourceKind = Literal["connector", "routine"]
type CanvasLiveConsent = Literal["none", "needed", "changed", "allowed"]
type CanvasFeedbackRating = Literal["good", "bad"]
type CanvasRenderTheme = Literal["light", "dark"]


def _none(value: object) -> bool:
    return value is None


class CanvasSourceView(BaseModel):
    """A live source's value as the Canvas draws it: the last read or set, else its snapshot
    (`as_of` null); `error` says why its last read failed, its value kept."""

    model_config = ConfigDict(extra="forbid")
    id: str
    kind: CanvasSourceKind
    value: JsonValue
    as_of: float | None
    error: str | None = Field(default=None, exclude_if=_none)
    connector: str | None = Field(default=None, exclude_if=_none)


class CanvasImageView(BaseModel):
    """A picture the Canvas holds, shown as `asset:<name>`; `digest` changes when it is replaced."""

    model_config = ConfigDict(extra="forbid")
    name: str
    media_type: str
    digest: str


class CanvasParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str = Field(
        min_length=1,
        max_length=100,
        description="A Canvas's published file: any of its versions' card names the Canvas.",
    )


class CanvasGetParams(CanvasParams):
    version: int | None = Field(
        default=None,
        ge=1,
        description="Specific version to read; null returns the newest version.",
    )


class CanvasVersionEntry(BaseModel):
    """One compiled version in a Canvas's history."""

    model_config = ConfigDict(extra="forbid")
    version: int
    file_id: str
    updated_at: float


class CanvasVersionsResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    canvas_id: str | None
    versions: list[CanvasVersionEntry]


class CanvasDiffParams(CanvasParams):
    from_version: int = Field(ge=1)
    to_version: int = Field(ge=1)


class CanvasDiffResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    diff: VersionDiffResult | None


class CanvasAllowLiveParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    file_id: str = Field(
        min_length=1,
        max_length=100,
        description="A Canvas's published file: any of its versions' card names the Canvas.",
    )


class CanvasFeedbackParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    file_id: str = Field(
        min_length=1,
        max_length=100,
        description="A Canvas's published file: any of its versions' card names the Canvas.",
    )
    rating: CanvasFeedbackRating | None = Field(
        description='User rating for the Canvas ("good" or "bad"), or null to clear it.'
    )


class CanvasFeedbackResult(BaseModel):
    """The saved Good/Bad page rating for the Canvas's current version, or null when cleared."""

    model_config = ConfigDict(extra="forbid")
    feedback: CanvasFeedbackRating | None


class CanvasLinkedRoutine(BaseModel):
    """A routine linked to a Canvas because it wrote a version or filled a routine data slot."""

    model_config = ConfigDict(extra="forbid")
    id: str
    name: str
    enabled: bool
    schedule: str | None = None
    last_run_at: float | None = None
    last_updated_at: float | None = None


class CanvasView(BaseModel):
    """A Canvas's newest version that compiled: its `module`, compiled for the sealed frame (the
    kit's `require` and React's JSX runtime), and the published file that version is."""

    model_config = ConfigDict(extra="forbid")
    canvas_id: str
    title: str
    version: int
    module: str
    file_id: str
    updated_at: float
    sources: list[CanvasSourceView] = Field(default_factory=list[CanvasSourceView])
    images: list[CanvasImageView] = Field(default_factory=list[CanvasImageView])
    live_consent: CanvasLiveConsent = "none"
    feedback: CanvasFeedbackRating | None = None
    linked_routines: list[CanvasLinkedRoutine] = Field(default_factory=list[CanvasLinkedRoutine])
    updated_by_routine: CanvasLinkedRoutine | None = None


class CanvasImageParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    canvas_id: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=64)


class CanvasImageResult(BaseModel):
    """The picture's bytes as base64 (at most 5 MB), or null when the Canvas holds none of that
    name."""

    model_config = ConfigDict(extra="forbid")
    media_type: str | None
    data: str | None


class CanvasRefreshResult(BaseModel):
    """Each source's value after the Canvas read its connectors (or, read under 2 s ago, as it
    was), and when it last read them."""

    model_config = ConfigDict(extra="forbid")
    sources: list[CanvasSourceView]
    refreshed_at: float | None


class CanvasGetResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    canvas: CanvasView | None


class CanvasRenderSource(BaseModel):
    """One live source value fed into an offscreen Canvas render."""

    model_config = ConfigDict(extra="forbid")
    value: JsonValue
    asOf: float | None = None


class CanvasRenderParams(BaseModel):
    """Render a compiled Canvas module offscreen on the connected desktop app and return its PNG."""

    model_config = ConfigDict(extra="forbid")
    module: str = Field(min_length=1)
    theme: CanvasRenderTheme | None = None
    width: int = Field(default=1280, ge=320, le=1920)
    height: int = Field(default=800, ge=320, le=2400)
    sources: dict[str, CanvasRenderSource] = Field(default_factory=dict[str, CanvasRenderSource])
    pictures: dict[str, str] = Field(default_factory=dict[str, str])


class CanvasRenderResult(BaseModel):
    """Captured PNG of a Canvas rendered in a hidden, sandboxed desktop window."""

    model_config = ConfigDict(extra="forbid")
    media_type: Literal["image/png"] = "image/png"
    data: str
    width: int
    height: int
    content_height: int
    theme: CanvasRenderTheme
    error: str | None = Field(default=None, exclude_if=_none)


CANVAS_DEVICE_METHODS: tuple[MethodContract[Any, Any], ...] = (
    MethodContract(
        "canvas.render",
        CanvasRenderParams,
        CanvasRenderResult,
        "Render a compiled Canvas module offscreen in a hidden sandboxed window and return a PNG.",
    ),
)
