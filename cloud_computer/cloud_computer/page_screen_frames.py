"""The Screen's page messages: Atlas's Chrome's page, live, to the desktop, and the user's input
back, through the engine's byte relay
(docs/adr/2026-12-07-the-screen-shows-atlas-chrome-live-and-take-over-happens-in-it.md).

Every message is one WebSocket binary message:

    offset 0       u8          kind
    offset 1       u32 BE      H, the header's length in bytes (0 < H <= MAX_HEADER)
    offset 5       H bytes     the header: a UTF-8 JSON object
    offset 5 + H   the rest    the body: a JPEG for `frame`, empty for every other known kind

Kinds 0x01-0x3F go to the viewer, 0x40-0x7F come from it. A kind this side doesn't know decodes
to None and is skipped, since the app and a service on another computer can be a version apart.
A known kind with a bad header, a message going the wrong way, or bytes that aren't this layout
are refused (FrameRefused): the service closes the socket 4400, the desktop drops it and
reconnects. The desktop's twin is desktop/src/renderer/app/screen/page-frames.ts; both pass
tests/page_screen_frames.json.
"""

import json
import math
import re
import struct
from collections.abc import Callable
from dataclasses import dataclass, fields
from typing import Any, Literal, cast, get_args

MAX_HEADER = 1024 * 1024
MAX_TEXT = 256 * 1024
"""The most UTF-16 code units (a JavaScript string's length) a `text` or `copied` carries."""
MAX_JPEG = 8 * 1024 * 1024
MAX_PNG = 16 * 1024 * 1024
MAX_FILE_BYTES = 16 * 1024 * 1024
MAX_DOWNLOADS = 32
MAX_SIDE = 16_384
MAX_SCALE = 16
MAX_URL = 8192
"""The longest address, in UTF-16 units, a `nav` carries."""
MAX_SEQ = 2**53 - 1
"""The largest integer a JSON number carries exactly to JavaScript."""
MAX_COUNT = 2**31 - 1

ALT, CTRL, META, SHIFT = 1, 2, 4, 8

Chrome = Literal["live", "closed"]
Keys = Literal["mac", "pc"]
PointerAction = Literal["down", "up", "move", "wheel"]
Button = Literal["left", "middle", "right", "none"]
KeyAction = Literal["down", "up"]
NavAction = Literal["back", "forward", "reload", "go"]
TabOp = Literal["switch", "new", "close"]
DialogKind = Literal["alert", "confirm", "prompt", "beforeunload"]
DownloadState = Literal["progressing", "completed", "failed", "unknown"]
MediaOp = Literal["toggle_mute", "toggle_play"]
CursorName = Literal[
    "default",
    "pointer",
    "text",
    "move",
    "grab",
    "grabbing",
    "not-allowed",
    "wait",
    "progress",
    "crosshair",
    "help",
    "zoom-in",
    "zoom-out",
    "col-resize",
    "row-resize",
    "ew-resize",
    "ns-resize",
    "nesw-resize",
    "nwse-resize",
    "all-scroll",
    "copy",
    "alias",
    "cell",
    "context-menu",
    "vertical-text",
    "none",
]
MAX_TABS = 64


class FrameRefused(ValueError):
    """Bytes that aren't a message of this layout, a message going the wrong way, or a message
    the layout can't carry."""


@dataclass(frozen=True, slots=True)
class PageFrame:
    """One picture of the page in front, a JPEG in the page's own shape. `seq` rises with each
    frame on a socket; a `pointer` names the frame it was aimed at."""

    seq: int
    jpeg: bytes


@dataclass(frozen=True, slots=True)
class Status:
    """`live`: a Chrome runs for the task and its page streams. `closed`: none runs now; the
    socket stays, and frames start again when one does. `window`: the task's Chrome is open in a
    window of its own too (Open in a window)."""

    chrome: Chrome
    window: bool


@dataclass(frozen=True, slots=True)
class Copied:
    text: str


@dataclass(frozen=True, slots=True)
class PageShown:
    """The address, title and history of the tab the viewer is shown, on connect and on change."""

    url: str
    title: str
    back: bool = False
    forward: bool = False


@dataclass(frozen=True, slots=True)
class GoRefused:
    """The bar's `go` to `url` wasn't sent to the page: an address Atlas's browser doesn't open,
    such as one on this computer or its network. The page stays where it was."""

    url: str


@dataclass(frozen=True, slots=True)
class TabItem:
    id: str
    url: str
    title: str
    active: bool


@dataclass(frozen=True, slots=True)
class TabsShown:
    """The open tabs of this task's Chrome, in order, with which one is shown."""

    tabs: list[TabItem]


@dataclass(frozen=True, slots=True)
class DialogShown:
    """A JavaScript alert/confirm/prompt/beforeunload open on the page, or closed (`open=False`)."""

    kind: DialogKind
    message: str
    default_text: str
    open: bool


@dataclass(frozen=True, slots=True)
class CrispFrame:
    """A lossless PNG picture of the settled page for `seq`, keeping text crisp at rest."""

    seq: int
    png: bytes


@dataclass(frozen=True, slots=True)
class CursorShown:
    """The CSS cursor under the user's pointer on the page."""

    cursor: CursorName


@dataclass(frozen=True, slots=True)
class FileChooserShown:
    """A page triggered a native file picker while the user held the browser in the pane."""

    multiple: bool
    open: bool


@dataclass(frozen=True, slots=True)
class DownloadItem:
    id: str
    name: str
    state: DownloadState
    received: int
    total: int


@dataclass(frozen=True, slots=True)
class DownloadsShown:
    """Current downloads for this task's Chrome."""

    downloads: list[DownloadItem]


@dataclass(frozen=True, slots=True)
class DownloadData:
    """Bytes of one completed download sent to the user's desktop on request."""

    id: str
    name: str
    data: bytes


@dataclass(frozen=True, slots=True)
class MediaShown:
    """Active audio/video playback state on the current page."""

    has_media: bool
    playing: bool
    muted: bool


@dataclass(frozen=True, slots=True)
class View:
    """The viewer's drawing area in CSS pixels, its display's pixel ratio, and the user's
    shortcut keys. Sent first, and again on every resize."""

    width: int
    height: int
    scale: float
    keys: Keys


@dataclass(frozen=True, slots=True)
class Pointer:
    """`x`, `y`: where on frame `seq`'s picture, 0 to 1 from its top left. `dx`, `dy`: a wheel's
    deltas in the viewer's CSS pixels, 0 for every other action."""

    seq: int
    x: float
    y: float
    action: PointerAction
    button: Button
    clicks: int
    modifiers: int
    dx: float
    dy: float


@dataclass(frozen=True, slots=True)
class Key:
    """A key as the viewer's DOM saw it (`KeyboardEvent.key`, `.code`, `.keyCode`, `.location`;
    `keyCode` on the wire). Text an input method composes comes as `text` instead."""

    action: KeyAction
    key: str
    code: str
    key_code: int
    modifiers: int
    repeat: bool
    location: int


@dataclass(frozen=True, slots=True)
class Text:
    text: str


@dataclass(frozen=True, slots=True)
class Copy:
    """Copy the page's selection out, answered by `copied`; `cut` deletes it after."""

    cut: bool


@dataclass(frozen=True, slots=True)
class Nav:
    """The browser bar: back, forward, reload, or `go` to `url` (empty for the others)."""

    action: NavAction
    url: str


@dataclass(frozen=True, slots=True)
class TabAction:
    """Switch to, open, or close a tab in the right-side browser pane."""

    action: TabOp
    tab_id: str
    url: str = ""


@dataclass(frozen=True, slots=True)
class DialogAnswer:
    """Accept or dismiss the active JavaScript dialog on the page."""

    accept: bool
    text: str = ""


@dataclass(frozen=True, slots=True)
class FindInPage:
    """Find text in the active tab; empty query clears the highlight."""

    query: str
    forward: bool = True


@dataclass(frozen=True, slots=True)
class ZoomPage:
    """Set page zoom factor (0.5 to 2.0, 1.0 resets)."""

    level: float


@dataclass(frozen=True, slots=True)
class FileUpload:
    """A file chosen or dropped by the user to attach to the active file input."""

    name: str
    data: bytes


@dataclass(frozen=True, slots=True)
class DownloadRequest:
    """Ask the service to stream back the bytes of completed download `id`."""

    id: str


@dataclass(frozen=True, slots=True)
class MediaAction:
    """Toggle playback or mute on media elements in the active page."""

    action: MediaOp


type ToViewer = (
    PageFrame
    | Status
    | Copied
    | PageShown
    | GoRefused
    | TabsShown
    | DialogShown
    | CrispFrame
    | CursorShown
    | FileChooserShown
    | DownloadsShown
    | DownloadData
    | MediaShown
)
type FromViewer = (
    View
    | Pointer
    | Key
    | Text
    | Copy
    | Nav
    | TabAction
    | DialogAnswer
    | FindInPage
    | ZoomPage
    | FileUpload
    | DownloadRequest
    | MediaAction
)

_HEAD = struct.Struct(">BI")
_JPEG_START = b"\xff\xd8"
_PNG_START = b"\x89PNG\r\n\x1a\n"
_SURROGATE = re.compile("[\ud800-\udfff]")
_WIRE_NAMES = {
    "key_code": "keyCode",
    "default_text": "defaultText",
    "tab_id": "tabId",
    "has_media": "hasMedia",
}


def _wire_value(value: Any) -> Any:
    if isinstance(value, list):
        return [_wire_value(each) for each in cast(list[Any], value)]
    if isinstance(value, TabItem):
        return {"id": value.id, "url": value.url, "title": value.title, "active": value.active}
    if isinstance(value, DownloadItem):
        return {
            "id": value.id,
            "name": value.name,
            "state": value.state,
            "received": value.received,
            "total": value.total,
        }
    return value


def encode(message: ToViewer | FromViewer) -> bytes:
    """The message's bytes. FrameRefused for one the other side would refuse."""
    kind = _KIND_OF[type(message)]
    if isinstance(message, PageFrame):
        body = message.jpeg
    elif isinstance(message, CrispFrame):
        body = message.png
    elif isinstance(message, (DownloadData, FileUpload)):
        body = message.data
    else:
        body = b""
    header = {
        _WIRE_NAMES.get(field.name, field.name): _wire_value(getattr(message, field.name))
        for field in fields(message)
        if field.name not in ("jpeg", "png", "data")
    }
    _PARSERS[kind](header, body)
    raw = _json(header).encode("utf-8")
    if len(raw) > MAX_HEADER:
        raise FrameRefused(f"a header carries at most {MAX_HEADER} bytes")
    return _HEAD.pack(kind, len(raw)) + raw + body


def decode_from_viewer(data: bytes) -> FromViewer | None:
    """What a viewer sent; None for a viewer's kind this service doesn't know."""
    kind, header, body = _split(data)
    if not 0x40 <= kind <= 0x7F:
        raise FrameRefused(f"kind {kind:#04x} doesn't come from the viewer")
    parse = _FROM_VIEWER.get(kind)
    return parse(header, body) if parse else None


def decode_to_viewer(data: bytes) -> ToViewer | None:
    """What the service sent, read as the desktop reads it; None for a kind it doesn't know."""
    kind, header, body = _split(data)
    if not 0x01 <= kind <= 0x3F:
        raise FrameRefused(f"kind {kind:#04x} doesn't go to the viewer")
    parse = _TO_VIEWER.get(kind)
    return parse(header, body) if parse else None


def _split(data: bytes) -> tuple[int, dict[str, Any], bytes]:
    if len(data) < _HEAD.size:
        raise FrameRefused("shorter than a message's head")
    kind, length = _HEAD.unpack_from(data)
    if not 0 < length <= MAX_HEADER or length > len(data) - _HEAD.size:
        raise FrameRefused("the header's length doesn't fit the message")
    try:
        header: object = json.loads(
            data[_HEAD.size : _HEAD.size + length].decode("utf-8"), parse_constant=_no_constant
        )
    except ValueError as error:
        raise FrameRefused("the header isn't UTF-8 JSON") from error
    if not isinstance(header, dict):
        raise FrameRefused("the header isn't a JSON object")
    return kind, cast(dict[str, Any], header), data[_HEAD.size + length :]


def _no_constant(name: str) -> None:
    raise FrameRefused(f"JSON has no {name}")


def _json(header: dict[str, Any]) -> str:
    plain = {
        name: int(value) if isinstance(value, float) and value.is_integer() else value
        for name, value in header.items()
    }
    text = json.dumps(plain, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return _SURROGATE.sub(lambda unit: f"\\u{ord(unit[0]):04x}", text)


def _field(header: dict[str, Any], name: str) -> Any:
    if name not in header:
        raise FrameRefused(f"the header has no {name}")
    return header[name]


def _int(header: dict[str, Any], name: str, least: int, most: int) -> int:
    value = _field(header, name)
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, bool) or not isinstance(value, int) or not least <= value <= most:
        raise FrameRefused(f"{name} is a whole number from {least} to {most}")
    return value


def _number(header: dict[str, Any], name: str, least: float, most: float) -> float:
    value = _field(header, name)
    if (
        isinstance(value, bool)
        or not isinstance(value, int | float)
        or not math.isfinite(value)
        or not least <= value <= most
    ):
        raise FrameRefused(f"{name} is a number from {least} to {most}")
    return float(value)


def _bool(header: dict[str, Any], name: str) -> bool:
    value = _field(header, name)
    if not isinstance(value, bool):
        raise FrameRefused(f"{name} is true or false")
    return value


def _optional_bool(header: dict[str, Any], name: str, default: bool = True) -> bool:
    if name not in header:
        return default
    return _bool(header, name)


def _string(header: dict[str, Any], name: str, most: int = MAX_HEADER) -> str:
    value = _field(header, name)
    if not isinstance(value, str) or len(value.encode("utf-16-le", "surrogatepass")) > 2 * most:
        raise FrameRefused(f"{name} is text of at most {most} UTF-16 units")
    return value


def _one_of[T: str](header: dict[str, Any], name: str, choices: tuple[T, ...]) -> T:
    value = _field(header, name)
    for choice in choices:
        if value == choice:
            return choice
    raise FrameRefused(f"{name} is one of {', '.join(choices)}")


def _no_body(body: bytes) -> None:
    if body:
        raise FrameRefused("only a frame carries a body")


def _frame(header: dict[str, Any], body: bytes) -> PageFrame:
    if not body.startswith(_JPEG_START) or len(body) > MAX_JPEG:
        raise FrameRefused(f"a frame carries a JPEG of at most {MAX_JPEG} bytes")
    return PageFrame(_int(header, "seq", 0, MAX_SEQ), bytes(body))


def _status(header: dict[str, Any], body: bytes) -> Status:
    _no_body(body)
    return Status(_one_of(header, "chrome", get_args(Chrome)), _bool(header, "window"))


def _copied(header: dict[str, Any], body: bytes) -> Copied:
    _no_body(body)
    return Copied(_string(header, "text", MAX_TEXT))


def _page(header: dict[str, Any], body: bytes) -> PageShown:
    _no_body(body)
    return PageShown(
        _string(header, "url"),
        _string(header, "title"),
        _optional_bool(header, "back", True),
        _optional_bool(header, "forward", True),
    )


def _go_refused(header: dict[str, Any], body: bytes) -> GoRefused:
    _no_body(body)
    return GoRefused(_string(header, "url", MAX_URL))


def _tabs(header: dict[str, Any], body: bytes) -> TabsShown:
    _no_body(body)
    raw = _field(header, "tabs")
    if not isinstance(raw, list) or len(cast(list[Any], raw)) > MAX_TABS:
        raise FrameRefused(f"tabs is a list of at most {MAX_TABS} items")
    items: list[TabItem] = []
    for each in cast(list[Any], raw):
        if not isinstance(each, dict):
            raise FrameRefused("each tab is a JSON object")
        entry = cast(dict[str, Any], each)
        items.append(
            TabItem(
                _string(entry, "id", 256),
                _string(entry, "url", MAX_URL),
                _string(entry, "title", MAX_URL),
                _bool(entry, "active"),
            )
        )
    return TabsShown(items)


def _dialog(header: dict[str, Any], body: bytes) -> DialogShown:
    _no_body(body)
    return DialogShown(
        _one_of(header, "kind", get_args(DialogKind)),
        _string(header, "message", MAX_URL),
        _string(header, "defaultText", MAX_URL),
        _bool(header, "open"),
    )


def _crisp_frame(header: dict[str, Any], body: bytes) -> CrispFrame:
    if not body.startswith(_PNG_START) or len(body) > MAX_PNG:
        raise FrameRefused(f"a crisp frame carries a PNG of at most {MAX_PNG} bytes")
    return CrispFrame(_int(header, "seq", 0, MAX_SEQ), bytes(body))


def _cursor(header: dict[str, Any], body: bytes) -> CursorShown:
    _no_body(body)
    return CursorShown(_one_of(header, "cursor", get_args(CursorName)))


def _file_chooser(header: dict[str, Any], body: bytes) -> FileChooserShown:
    _no_body(body)
    return FileChooserShown(_bool(header, "multiple"), _bool(header, "open"))


def _downloads(header: dict[str, Any], body: bytes) -> DownloadsShown:
    _no_body(body)
    raw = _field(header, "downloads")
    if not isinstance(raw, list) or len(cast(list[Any], raw)) > MAX_DOWNLOADS:
        raise FrameRefused(f"downloads is a list of at most {MAX_DOWNLOADS} items")
    items: list[DownloadItem] = []
    for each in cast(list[Any], raw):
        if not isinstance(each, dict):
            raise FrameRefused("each download is a JSON object")
        entry = cast(dict[str, Any], each)
        items.append(
            DownloadItem(
                _string(entry, "id", 128),
                _string(entry, "name", 255),
                _one_of(entry, "state", get_args(DownloadState)),
                _int(entry, "received", 0, MAX_SEQ),
                _int(entry, "total", 0, MAX_SEQ),
            )
        )
    return DownloadsShown(items)


def _download_data(header: dict[str, Any], body: bytes) -> DownloadData:
    if len(body) > MAX_FILE_BYTES:
        raise FrameRefused(f"a download carries at most {MAX_FILE_BYTES} bytes")
    return DownloadData(_string(header, "id", 128), _string(header, "name", 255), bytes(body))


def _view(header: dict[str, Any], body: bytes) -> View:
    _no_body(body)
    scale = _number(header, "scale", 0, MAX_SCALE)
    if scale == 0:
        raise FrameRefused("scale is above 0")
    return View(
        _int(header, "width", 1, MAX_SIDE),
        _int(header, "height", 1, MAX_SIDE),
        scale,
        _one_of(header, "keys", get_args(Keys)),
    )


def _pointer(header: dict[str, Any], body: bytes) -> Pointer:
    _no_body(body)
    return Pointer(
        _int(header, "seq", 0, MAX_SEQ),
        _number(header, "x", 0, 1),
        _number(header, "y", 0, 1),
        _one_of(header, "action", get_args(PointerAction)),
        _one_of(header, "button", get_args(Button)),
        _int(header, "clicks", 0, MAX_COUNT),
        _int(header, "modifiers", 0, ALT | CTRL | META | SHIFT),
        _number(header, "dx", -math.inf, math.inf),
        _number(header, "dy", -math.inf, math.inf),
    )


def _key(header: dict[str, Any], body: bytes) -> Key:
    _no_body(body)
    return Key(
        _one_of(header, "action", get_args(KeyAction)),
        _string(header, "key"),
        _string(header, "code"),
        _int(header, "keyCode", 0, MAX_COUNT),
        _int(header, "modifiers", 0, ALT | CTRL | META | SHIFT),
        _bool(header, "repeat"),
        _int(header, "location", 0, 3),
    )


def _text(header: dict[str, Any], body: bytes) -> Text:
    _no_body(body)
    return Text(_string(header, "text", MAX_TEXT))


def _copy(header: dict[str, Any], body: bytes) -> Copy:
    _no_body(body)
    return Copy(_bool(header, "cut"))


def _nav(header: dict[str, Any], body: bytes) -> Nav:
    _no_body(body)
    return Nav(_one_of(header, "action", get_args(NavAction)), _string(header, "url", MAX_URL))


def _tab_action(header: dict[str, Any], body: bytes) -> TabAction:
    _no_body(body)
    return TabAction(
        _one_of(header, "action", get_args(TabOp)),
        _string(header, "tabId", 256),
        _string(header, "url", MAX_URL),
    )


def _dialog_answer(header: dict[str, Any], body: bytes) -> DialogAnswer:
    _no_body(body)
    return DialogAnswer(_bool(header, "accept"), _string(header, "text", MAX_URL))


def _find(header: dict[str, Any], body: bytes) -> FindInPage:
    _no_body(body)
    return FindInPage(_string(header, "query", 1024), _bool(header, "forward"))


def _zoom(header: dict[str, Any], body: bytes) -> ZoomPage:
    _no_body(body)
    return ZoomPage(_number(header, "level", 0.5, 2.0))


def _file_upload(header: dict[str, Any], body: bytes) -> FileUpload:
    if len(body) > MAX_FILE_BYTES:
        raise FrameRefused(f"an upload carries at most {MAX_FILE_BYTES} bytes")
    name = _string(header, "name", 255)
    if not name:
        raise FrameRefused("upload name is not empty")
    return FileUpload(name, bytes(body))


def _download_get(header: dict[str, Any], body: bytes) -> DownloadRequest:
    _no_body(body)
    download_id = _string(header, "id", 128)
    if not download_id:
        raise FrameRefused("download id is not empty")
    return DownloadRequest(download_id)


def _media_shown(header: dict[str, Any], body: bytes) -> MediaShown:
    _no_body(body)
    return MediaShown(_bool(header, "hasMedia"), _bool(header, "playing"), _bool(header, "muted"))


def _media_action(header: dict[str, Any], body: bytes) -> MediaAction:
    _no_body(body)
    return MediaAction(_one_of(header, "action", get_args(MediaOp)))


_TO_VIEWER: dict[int, Callable[[dict[str, Any], bytes], ToViewer]] = {
    0x01: _frame,
    0x02: _status,
    0x03: _copied,
    0x04: _page,
    0x05: _go_refused,
    0x06: _tabs,
    0x07: _dialog,
    0x08: _crisp_frame,
    0x09: _cursor,
    0x0A: _file_chooser,
    0x0B: _downloads,
    0x0C: _download_data,
    0x0D: _media_shown,
}
_FROM_VIEWER: dict[int, Callable[[dict[str, Any], bytes], FromViewer]] = {
    0x41: _view,
    0x42: _pointer,
    0x43: _key,
    0x44: _text,
    0x45: _copy,
    0x46: _nav,
    0x47: _tab_action,
    0x48: _dialog_answer,
    0x49: _find,
    0x4A: _zoom,
    0x4B: _file_upload,
    0x4C: _download_get,
    0x4D: _media_action,
}
_PARSERS: dict[int, Callable[[dict[str, Any], bytes], ToViewer | FromViewer]] = {
    **_TO_VIEWER,
    **_FROM_VIEWER,
}
_KIND_OF: dict[type, int] = {
    PageFrame: 0x01,
    Status: 0x02,
    Copied: 0x03,
    PageShown: 0x04,
    GoRefused: 0x05,
    TabsShown: 0x06,
    DialogShown: 0x07,
    CrispFrame: 0x08,
    CursorShown: 0x09,
    FileChooserShown: 0x0A,
    DownloadsShown: 0x0B,
    DownloadData: 0x0C,
    MediaShown: 0x0D,
    View: 0x41,
    Pointer: 0x42,
    Key: 0x43,
    Text: 0x44,
    Copy: 0x45,
    Nav: 0x46,
    TabAction: 0x47,
    DialogAnswer: 0x48,
    FindInPage: 0x49,
    ZoomPage: 0x4A,
    FileUpload: 0x4B,
    DownloadRequest: 0x4C,
    MediaAction: 0x4D,
}
