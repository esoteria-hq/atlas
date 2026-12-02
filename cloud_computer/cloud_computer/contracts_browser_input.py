"""Strict browser input and observation requests on the cloud HTTP boundary."""

from typing import Literal, Self

from pydantic import Field, model_validator

from cloud_computer.contracts_base import BrowserRequest, TaskFolder, Trigger
from cloud_computer.contracts_base import Contract as _Contract


class NavigateRequest(BrowserRequest):
    url: str
    # Open it in a new tab in front, leaving the current one open behind it.
    new_tab: bool = False


class EvidenceRequest(BrowserRequest):
    ref: int | None = None
    target: int | None = None
    key: str | None = None
    text: str | None = None


class ParkRequest(BrowserRequest):
    ref: int | None = None
    x: int | None = Field(default=None, strict=True, ge=0)
    y: int | None = Field(default=None, strict=True, ge=0)
    field: int | None = None
    text: str | None = None

    @model_validator(mode="after")
    def one_target(self) -> Self:
        if (self.x is None) != (self.y is None):
            raise ValueError("Provide both x and y for a pixel proposal.")
        if (self.field is None) != (self.text is None):
            raise ValueError("Provide both field and text for a typed proposal.")
        if sum((self.ref is not None, self.x is not None, self.field is not None)) > 1:
            raise ValueError("Choose one proposal target: ref, pixel, typed field, or focus.")
        return self


class BrowserObserveRequest(_Contract):
    session_id: str
    trigger: Trigger
    task_id: str = Field(min_length=1, max_length=128)
    epoch: int = Field(ge=0, le=2147483647)
    folder: TaskFolder = None
    expected_evidence: str | None = None


type PointerMode = Literal["click", "hover", "double", "right", "hold"]
"""How the pointer works a target; `hold` presses it for `hold_ms` before letting go, as a
press-and-hold check asks."""


class PointerRequest(_Contract):
    mode: PointerMode = "click"
    # A press-and-hold check asks for a few seconds; the hold stays well inside the 25-second
    # budget an action has, with its checks and the page read after it.
    hold_ms: int | None = Field(default=None, strict=True, ge=100, le=10_000)
    modifiers: list[Literal["Alt", "Control", "Meta", "Shift"]] = Field(
        default_factory=list[Literal["Alt", "Control", "Meta", "Shift"]], max_length=4
    )

    @model_validator(mode="after")
    def held_for(self) -> Self:
        if (self.mode == "hold") != (self.hold_ms is not None):
            raise ValueError("Give hold_ms with mode hold, and only then.")
        return self


class BrowserPixelRequest(BrowserObserveRequest, PointerRequest):
    observation_id: str = Field(min_length=1, max_length=128)
    x: int = Field(strict=True, ge=0)
    y: int = Field(strict=True, ge=0)


class SnapshotRequest(BrowserRequest):
    pass


class ElementRequest(BrowserRequest):
    """An action on the element a snapshot numbered `ref`."""

    ref: int


class ResourceRequest(BrowserRequest):
    ref: int | None = Field(default=None, strict=True, ge=1, le=2**53 - 1)
    name: str | None = Field(
        default=None, strict=True, min_length=1, max_length=220, pattern=r"^[^/\\\x00-\x1f\x7f]+$"
    )
    max_bytes: int = Field(default=50_000_000, strict=True, ge=1, le=50_000_000)


class DragRequest(ElementRequest):
    """Drag the element numbered `ref` onto the one numbered `target`."""

    target: int


class ClickRequest(ElementRequest, PointerRequest):
    checked: bool | None = Field(default=None, strict=True)


class TypeRequest(ElementRequest):
    text: str
    append: bool = False


class SelectRequest(ElementRequest):
    option: str | None = None
    options: list[str] | None = Field(default=None, max_length=50)

    @model_validator(mode="after")
    def one_selection(self) -> Self:
        if (self.option is None) == (self.options is None):
            raise ValueError("Provide one option or a desired list of options.")
        return self


class WaitRequest(BrowserRequest):
    text: str | None = Field(default=None, min_length=1, max_length=500)
    ref: int | None = None
    state: Literal["visible", "hidden", "enabled", "disabled", "checked", "unchecked"] = "visible"
    timeout: float = Field(default=5, gt=0, le=20)

    @model_validator(mode="after")
    def one_condition(self) -> Self:
        if (self.text is None) == (self.ref is None):
            raise ValueError("Provide visible text or an observed element ref.")
        if self.text is not None and self.state != "visible":
            raise ValueError("Text waits use visible state.")
        return self


class HistoryRequest(BrowserRequest):
    action: Literal["forward", "refresh"]


class UploadRequest(ElementRequest):
    path: str | None = None
    paths: list[str] | None = Field(default=None, max_length=20)

    @model_validator(mode="after")
    def one_source(self) -> Self:
        if (self.path is None) == (self.paths is None):
            raise ValueError("Provide one path or a complete desired list of paths; [] clears.")
        return self


class PressRequest(BrowserRequest):
    key: str


class ScrollRequest(BrowserRequest):
    """Scroll the page, or inside the element numbered `ref` (a list, a panel), by `pages`
    screens: browser-use's ScrollAction."""

    direction: Literal["up", "down", "left", "right"]
    pages: float = Field(default=1.0, gt=0, le=20)
    ref: int | None = None
    to_text: str | None = Field(default=None, max_length=500)


class TabsRequest(BrowserRequest):
    action: Literal["list", "switch", "close"]
    tab: int | None = None


class CropBounds(_Contract):
    x: int = Field(strict=True, ge=0)
    y: int = Field(strict=True, ge=0)
    width: int = Field(strict=True, ge=1, le=1920)
    height: int = Field(strict=True, ge=1, le=1080)


class BrowserCropRequest(BrowserObserveRequest):
    observation_id: str = Field(min_length=1, max_length=128)
    crop: CropBounds


class DialogEvidenceRequest(BrowserRequest):
    dialog_id: str = Field(min_length=1, max_length=128)


class DialogRequest(DialogEvidenceRequest):
    accept: bool = Field(strict=True)


class PixelPoint(_Contract):
    x: int = Field(strict=True, ge=0)
    y: int = Field(strict=True, ge=0)


class BrowserGestureRequest(BrowserObserveRequest):
    observation_id: str = Field(min_length=1, max_length=128)
    path: list[PixelPoint] = Field(min_length=2, max_length=32)
    duration: float = Field(default=0.3, strict=True, ge=0.05, le=3, allow_inf_nan=False)


class RegionDiscoverRequest(BrowserRequest):
    max_regions: int = Field(default=30, strict=True, ge=1, le=50)


class RegionReadRequest(BrowserRequest):
    scope_id: str = Field(min_length=1, max_length=128)
    depth: int = Field(default=12, strict=True, ge=1, le=32)
    max_nodes: int = Field(default=1000, strict=True, ge=1, le=5000)
    max_chars: int = Field(default=6000, strict=True, ge=100, le=30000)
    interactive_only: bool = Field(default=False, strict=True)
    start: int = Field(default=0, strict=True, ge=0, le=2000000)
    revision: str | None = Field(
        default=None, min_length=64, max_length=64, pattern="^[a-f0-9]{64}$"
    )

    @model_validator(mode="after")
    def continuation(self) -> Self:
        if self.start and self.revision is None:
            raise ValueError("Region continuation requires its previous revision.")
        return self


class RunCodeRequest(BrowserRequest):
    """browser_run_code: one async Playwright function, `async (page) => { …; return value; }`."""

    code: str = Field(min_length=1, max_length=16_384)
