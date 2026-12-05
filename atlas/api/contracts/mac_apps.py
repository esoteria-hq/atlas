"""What the userComputerUse Subagent asks of Apps on the user's computer over the device line: one
app driven in the background through the Helper's `app-*` commands (desktop/native/contract.md,
"Driving one app in the background"), each ask one command, its fields as the Helper takes them
but a drag's (docs/adr/2026-10-30-atlas-drives-apps-on-the-users-computer-through-the-helper.md).

A field left null is left out of the command. Points are pixels on the Helper's 1280×800 canvas.
An aim is `element` with its `snapshot` (from the app's latest `apps.state`), or `x` and `y`."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

# The canvas every screenshot is drawn on, and every point is on.
CANVAS_WIDTH, CANVAS_HEIGHT = 1280, 800
# The longest pause one `apps.wait` makes (the Helper's own limit).
MOST_WAIT_MS = 3000

type CanvasX = Annotated[float, Field(ge=0, lt=CANVAS_WIDTH)]
type CanvasY = Annotated[float, Field(ge=0, lt=CANVAS_HEIGHT)]
type Pid = Annotated[int, Field(ge=1)]
type MouseButton = Literal["left", "right", "middle"]
# How the Helper did an action: an Accessibility action or attribute, a click done by pressing,
# focusing or opening the element's menu, or events posted to the app (sent, not confirmed).
type AppActedVia = Literal["ax", "ax_press", "ax_focus", "ax_menu", "events"]


class AppRunning(BaseModel):
    """An app with a Dock icon running on the computer."""

    model_config = ConfigDict(extra="forbid")

    name: str
    pid: int
    bundle_id: str | None = None
    checks_bundle_id: bool = False
    # In front of the user's screen now.
    active: bool
    hidden: bool


class AppsListParams(BaseModel):
    """Every app with a Dock icon running now."""

    model_config = ConfigDict(extra="forbid")


class AppsListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    apps: list[AppRunning]


class AppsResolveParams(BaseModel):
    """One app by its name or its bundle id, exactly one, ignoring case.

    With `launch`, it is opened when it is installed but not running."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    bundle_id: str | None = None
    launch: bool | None = None


class AppsResolveResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    app: AppRunning
    # This ask opened it.
    launched: bool


class AppsPermissionsParams(BaseModel):
    """Whether Accessibility and Screen Recording let Atlas drive and see apps here.

    It asks the user nothing."""

    model_config = ConfigDict(extra="forbid")


class AppsPermissionsResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    accessibility: bool
    screen_recording: bool


class AppWindow(BaseModel):
    """One of the app's windows on screen, in global points."""

    model_config = ConfigDict(extra="forbid")

    id: int
    title: str | None = None
    subrole: str | None = None
    x: float
    y: float
    width: float
    height: float


class CanvasRect(BaseModel):
    """A rectangle in canvas pixels; it may fall outside the canvas."""

    model_config = ConfigDict(extra="forbid")

    x: int
    y: int
    width: int
    height: int


class AppElement(BaseModel):
    """One element of the window's accessibility tree, aimed at by its `id`.

    `value` is cut at 200 characters, and a password field's is never read."""

    model_config = ConfigDict(extra="forbid")

    id: int
    parent: int | None = None
    role: str
    subrole: str | None = None
    title: str | None = None
    description: str | None = None
    placeholder: str | None = None
    value: str | float | None = None
    # `apps.set_value` can change it.
    settable: bool | None = None
    enabled: bool | None = None
    focused: bool | None = None
    selected: bool | None = None
    frame: CanvasRect | None = None
    # What `apps.action` takes for it, such as AXPress.
    actions: list[str] | None = None


class AppTargetParams(BaseModel):
    """A PID and the app identity the helper must verify before using it."""

    model_config = ConfigDict(extra="forbid")

    pid: Pid
    expected_bundle_id: str | None = None


class AppsStateParams(AppTargetParams):
    """A window's accessibility tree, as a new snapshot replacing the app's last.

    With `menus`, the menu bar's items too. No `window`: the app's focused window, else its
    first."""

    window: int | None = None
    menus: bool | None = None


class AppsStateResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    app: AppRunning
    window: AppWindow
    # Canvas pixels per point.
    scale: float
    windows: list[AppWindow]
    snapshot: str
    # In reading order, a parent before its children, at most 400.
    elements: list[AppElement]
    focused: int | None = None
    # The walk stopped short of the whole tree.
    truncated: bool


class AppPicture(BaseModel):
    model_config = ConfigDict(extra="forbid")

    media_type: Literal["image/jpeg"]
    # Base64.
    data: str


class AppsScreenshotParams(AppTargetParams):
    """A picture of the window on the canvas, drawn at its top-left, the rest black."""

    window: int | None = None


class AppsScreenshotResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    image: AppPicture
    width: int
    height: int
    window: AppWindow
    scale: float


class AppActed(BaseModel):
    """The action was done, and how."""

    model_config = ConfigDict(extra="forbid")

    via: AppActedVia


class AppsClickParams(AppTargetParams):
    window: int | None = None
    element: int | None = None
    snapshot: str | None = None
    x: CanvasX | None = None
    y: CanvasY | None = None
    button: MouseButton | None = None
    clicks: Annotated[int, Field(ge=1, le=3)] | None = None


class CanvasPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    x: CanvasX
    y: CanvasY


class AppsDragParams(AppTargetParams):
    """A press at `start`, moved to `end` and let go: the Helper's `from` and `to`."""

    window: int | None = None
    start: CanvasPoint
    end: CanvasPoint
    button: MouseButton | None = None


class AppsMoveParams(AppTargetParams):
    """The pointer moved over the aim, for a hover; the real cursor stays where it is."""

    window: int | None = None
    element: int | None = None
    snapshot: str | None = None
    x: CanvasX | None = None
    y: CanvasY | None = None


type ScrollDirection = Literal["up", "down", "left", "right"]


class AppsScrollParams(AppTargetParams):
    """`amount` steps (3 when null), each a tenth of the scroll area's visible size."""

    window: int | None = None
    element: int | None = None
    snapshot: str | None = None
    x: CanvasX | None = None
    y: CanvasY | None = None
    direction: ScrollDirection
    amount: Annotated[int, Field(ge=1, le=50)] | None = None


class AppsKeyParams(AppTargetParams):
    """A key, with modifiers joined by `+`: `cmd+shift+s`, `Return`."""

    key: Annotated[str, Field(min_length=1)]


class AppsTypeParams(AppTargetParams):
    """Words inserted at a field's selection, then read back.

    The field is `element`'s, else the one the app's last click selected, else its focused
    element."""

    text: Annotated[str, Field(min_length=1, max_length=20_000)]
    element: int | None = None
    snapshot: str | None = None


class AppsSetValueParams(AppTargetParams):
    """The element's whole value replaced, and read back."""

    element: int
    snapshot: str
    value: str | float


class AppsActionParams(AppTargetParams):
    """One of the actions the element lists, such as AXPress."""

    element: int
    snapshot: str
    action: Annotated[str, Field(min_length=1)]


class AppsWaitParams(BaseModel):
    """A pause on the computer before the next ask."""

    model_config = ConfigDict(extra="forbid")

    ms: Annotated[int, Field(ge=1, le=MOST_WAIT_MS)]


class AppsWaitResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
