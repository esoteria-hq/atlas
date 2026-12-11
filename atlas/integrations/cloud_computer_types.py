"""Values and interfaces carried by the cloud computer's HTTP and Screen transports."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Literal, Protocol, cast

from atlas.computer_lifecycle import ComputerLifecycle as ComputerLifecycle
from atlas.computer_lifecycle import ComputerState as ComputerState
from atlas.computer_lifecycle import HeldBy as HeldBy

type BrowsingRoute = Literal["cloud", "mac"]
"""How the cloud computer's browser reaches sites: the Cloud route, straight from the cloud
computer, or the Mac route, through a Mac's own connection."""

type PageChange = Literal["navigated", "changed", "none", "loading"]
"""What an action did to the page in front, as the cloud computer's probe saw it: another
document is in front, the page (its content, field values, scrolling or a same-site frame)
changed, none of that changed, or a new page was still on its way when it was read."""
_PAGE_CHANGES: tuple[PageChange, ...] = ("navigated", "changed", "none", "loading")


@dataclass(frozen=True)
class Challenge:
    """What stands in the way on a page: Cloudflare's check, a CAPTCHA, the page refused, an
    automated-browsing block (`bot_wall`), or a standalone sign-in gate (`login_wall`); `route`
    is the one it was seen on."""

    kind: Literal["cloudflare", "captcha", "refused", "bot_wall", "login_wall"]
    detail: str
    route: BrowsingRoute = "cloud"


@dataclass(frozen=True)
class HiddenInstructions:
    """Visually hidden instructions aimed at an AI found on a page: only the site and how many,
    never the hidden words themselves."""

    site: str
    count: int


@dataclass(frozen=True)
class InputOutcome:
    value: str
    matches: bool
    autocomplete: bool = False
    truncated: bool = False


@dataclass(frozen=True)
class ControlOutcome:
    checked: bool | None = None
    selected: list[str] | None = None
    matches: bool | None = None
    detail: str = ""


@dataclass(frozen=True)
class DownloadOutcome:
    path: str
    name: str
    size: int
    attribution: Literal["unconfirmed"] = "unconfirmed"


@dataclass(frozen=True)
class DownloadStatus:
    id: str
    name: str
    state: Literal["progressing", "completed", "failed", "unknown"]
    received: int
    total: int
    file: DownloadOutcome | None
    detail: str


@dataclass(frozen=True)
class WaitOutcome:
    matched: bool
    timed_out: bool
    loading: bool
    detail: str


@dataclass(frozen=True)
class DialogOutcome:
    id: str
    kind: Literal["alert", "confirm", "prompt", "beforeunload"]
    message: str
    state: Literal["pending", "accepted", "cancelled", "unknown"]


@dataclass(frozen=True)
class _PageObservation:
    """The document in front: its address, title, snapshot, safety signals and clock."""

    url: str
    title: str
    snapshot: str
    notice: str | None = None
    challenge: Challenge | None = None
    hidden_instructions: HiddenInstructions | None = None
    time_zone: str | None = None


@dataclass(frozen=True)
class _PageBrowserState(_PageObservation):
    """Browser-level state attached to a page observation: dialogs, new tabs and downloads."""

    download_status: tuple[DownloadStatus, ...] = ()
    download_updates: tuple[DownloadOutcome, ...] = ()
    new_tabs: tuple["Tab", ...] = ()
    tab_notice: str | None = None
    dialog: DialogOutcome | None = None


@dataclass(frozen=True)
class Page(_PageBrowserState):
    """The page in front on the cloud computer: its address, title and snapshot, where each
    element Atlas can act on is numbered `[N]`; `notice` is anything that happened on the way
    Atlas should know (a crashed tab opened again); `challenge` what stands in its way;
    `time_zone` the clock its browser keeps, which a time the page shows is in; `change` what
    the action did to the page (None after a read)."""

    wait: WaitOutcome | None = None
    input: InputOutcome | None = None
    control: ControlOutcome | None = None
    change: PageChange | None = None


@dataclass(frozen=True)
class Holder:
    """Who holds a task's mouse and keyboard, as the cloud computer said (its `ControlState`), and
    its `epoch`, which moves on each time control changes hands: an older answer never undoes a
    newer one."""

    held_by: HeldBy
    epoch: int
    shown: bool = False


@dataclass(frozen=True)
class ComputerUpdate:
    """What the cloud computer is doing for a session, for the user to see: waiting for another
    session to finish with the browser, or using it on the page named; `reason` says why it
    can't wake, in the broker's words; `route`, how its browser reaches sites now, and `held_by`,
    who holds the task's mouse and keyboard, and `lifecycle`, the stage the machine broker last
    said, are stamped as the session is told (`SessionUpdates.tell`), whatever its maker said."""

    state: ComputerState
    page_title: str | None = None
    page_url: str | None = None
    reason: str | None = None
    task_id: str | None = None
    route: BrowsingRoute = "cloud"
    held_by: HeldBy = "atlas"
    lifecycle: ComputerLifecycle = "ready"


type Listener = Callable[[str, ComputerUpdate], None]


class ScreenClosed(Exception):
    """The Screen's link to the cloud computer closed."""


class ScreenLink(Protocol):
    """One viewer's link to the cloud computer's Screen: bytes both ways."""

    async def send(self, data: bytes) -> None: ...

    async def receive(self) -> bytes:
        """The next bytes the screen sent; ScreenClosed once the link is closed."""
        ...

    async def close(self) -> None: ...


type ScreenOpener = Callable[[str], Awaitable[ScreenLink]]


@dataclass(frozen=True)
class Picture:
    """What the page in front looks like: a JPEG, base64."""

    url: str
    title: str
    jpeg: str


@dataclass(frozen=True)
class CommandRun:
    """How a terminal command went: its exit code (None when it was killed), its output (both
    streams, the first 1 MB), and whether it timed out, was stopped or was cut."""

    exit_code: int | None
    output: str
    timed_out: bool
    stopped: bool
    cut: bool


@dataclass(frozen=True)
class FileInfo:
    name: str
    size: int
    digest: str = ""


type AudioCaptureStatus = Literal["running", "completed", "partial", "failed"]


@dataclass(frozen=True)
class AudioCapture:
    """Result of a bounded virtual-sink audio capture on the cloud computer."""

    status: AudioCaptureStatus
    path: str | None = None
    size: int = 0
    digest: str | None = None
    partial: bool = False
    detail: str | None = None
    epoch: int | None = None


def audio_capture_from_response(answer: dict[str, Any]) -> AudioCapture:
    path = answer.get("path")
    digest = answer.get("digest")
    detail = answer.get("detail")
    epoch = answer.get("epoch")
    size = answer.get("size", 0)
    raw_status = answer.get("status")
    status: AudioCaptureStatus = (
        raw_status if raw_status in {"running", "completed", "partial", "failed"} else "failed"
    )
    return AudioCapture(
        status=status,
        path=path if isinstance(path, str) and path else None,
        size=size if type(size) is int and size >= 0 else 0,
        digest=digest if isinstance(digest, str) and digest else None,
        partial=answer.get("partial") is True,
        detail=detail if isinstance(detail, str) and detail else None,
        epoch=epoch if type(epoch) is int else None,
    )


@dataclass(frozen=True)
class Tab:
    tab: int
    url: str
    title: str
    current: bool


@dataclass(frozen=True)
class Tabs:
    """The open tabs, numbered from 1, and the page switched to after a switch."""

    tabs: list[Tab]
    page: Page | None = None


@dataclass(frozen=True)
class ParkedField:
    """A text field on a parked page: the label the user sees beside it, and its words."""

    label: str
    value: str
    # An input, which holds one line: a line break in it is refused.
    one_line: bool = False


@dataclass(frozen=True)
class Parked:
    """A page held still for the user's yes
    (docs/adr/2026-10-10-a-browser-send-is-parked-until-the-rep-approves.md): its address and
    title, the button Atlas would click, each text field's label and words in page order, a picture
    of it (a JPEG, base64), and the words of its total line ("" when it names none)."""

    parked_id: str
    url: str
    title: str
    button: str
    fields: list[ParkedField]
    picture: str
    total: str = ""


type SendOutcome = Literal["sent", "changed", "expired", "unknown"]


@dataclass(frozen=True)
class SendResult:
    """How sending a parked page went: sent; changed (a field no longer said what the card
    showed, so nothing was clicked); expired (the page reloaded, closed or waited too long);
    unknown (it was clicked, but the page never settled). `detail` says so in the user's words."""

    outcome: SendOutcome
    detail: str


@dataclass(frozen=True)
class Asker:
    """Who is asking the cloud computer: the engine's session and what started its run
    (`chat`, `compose`, `job`, `event`; an engine Round is a `job` on the service's wire), and
    the task folder in the home folder its relative paths start in (`chats/<name>`; None:
    the old per-task folders,
    docs/adr/2026-10-31-one-home-folder-on-the-cloud-computer.md)."""

    session_id: str
    trigger: str
    task_id: str | None = None
    epoch: int | None = None
    before_dispatch: Callable[[], None] | None = None
    expected_evidence: str | None = None
    folder: str | None = None
    browser_only: bool = False

    def __post_init__(self) -> None:
        # The service's published wire knows background jobs, not the engine's Round kind.
        if self.trigger == "round":
            object.__setattr__(self, "trigger", "job")

    def identity_fields(self) -> dict[str, str | int]:
        """Authenticated request identity; tool arguments cannot override these fields."""
        return {
            "session_id": self.session_id,
            "trigger": self.trigger,
            **({"task_id": self.task_id} if self.task_id else {}),
            **({"epoch": self.epoch} if self.epoch is not None else {}),
            **({"folder": self.folder} if self.folder else {}),
        }


def page_from_response(answer: dict[str, Any]) -> Page:
    notice, challenge = answer.get("notice"), answer.get("challenge")
    return Page(
        url=str(answer["url"]),
        title=str(answer["title"]),
        snapshot=str(answer["snapshot"]),
        notice=notice if isinstance(notice, str) else None,
        new_tabs=_new_tabs(answer.get("new_tabs")),
        tab_notice=str(answer["tab_notice"])[:300] if answer.get("tab_notice") else None,
        challenge=challenge_from_response(challenge),
        hidden_instructions=hidden_instructions_from_response(answer.get("hidden_instructions")),
        dialog=_dialog_outcome(answer.get("dialog")),
        wait=_wait_outcome(answer.get("wait")),
        input=_input_outcome(answer.get("input")),
        control=_control_outcome(answer.get("control")),
        download_status=download_status_from(answer.get("download_status")),
        download_updates=_downloads(answer.get("download_updates")),
        time_zone=zone if isinstance(zone := answer.get("time_zone"), str) else None,
        change=next((kind for kind in _PAGE_CHANGES if kind == answer.get("change")), None),
    )


def tabs_from_response(answer: dict[str, Any]) -> Tabs:
    tabs = [
        Tab(
            tab=int(each["tab"]),
            url=str(each["url"]),
            title=str(each["title"]),
            current=bool(each["current"]),
        )
        for each in cast(list[dict[str, Any]], answer["tabs"])
    ]
    page = answer.get("page")
    return Tabs(tabs, page_from_response(cast(dict[str, Any], page)) if page else None)


_CHALLENGE_KINDS: tuple[
    Literal["cloudflare", "captcha", "refused", "bot_wall", "login_wall"], ...
] = ("cloudflare", "captcha", "refused", "bot_wall", "login_wall")


def challenge_from_response(value: object) -> Challenge | None:
    if not isinstance(value, dict):
        return None
    data = cast(dict[str, object], value)
    kind = data.get("kind")
    if kind not in _CHALLENGE_KINDS:
        return None
    route: BrowsingRoute = "mac" if data.get("route") == "mac" else "cloud"
    return Challenge(kind=kind, detail=str(data.get("detail", "")), route=route)


def hidden_instructions_from_response(value: object) -> HiddenInstructions | None:
    if not isinstance(value, dict):
        return None
    data = cast(dict[str, object], value)
    site, count = data.get("site"), data.get("count")
    if not isinstance(site, str) or not site or type(count) is not int or count < 1:
        return None
    return HiddenInstructions(site=site[:255], count=count)


def _input_outcome(value: object) -> InputOutcome | None:
    if not isinstance(value, dict):
        return None
    data = cast(dict[str, object], value)
    accepted, matches = data.get("value"), data.get("matches")
    if not isinstance(accepted, str) or not isinstance(matches, bool):
        return None
    return InputOutcome(
        value=accepted[:500],
        matches=matches,
        autocomplete=data.get("autocomplete") is True,
        truncated=data.get("truncated") is True or len(accepted) > 500,
    )


def _downloads(value: object) -> tuple[DownloadOutcome, ...]:
    if not isinstance(value, list):
        return ()
    results: list[DownloadOutcome] = []
    for item in cast(list[object], value)[:20]:
        if not isinstance(item, dict):
            continue
        data = cast(dict[str, object], item)
        path, name, size = data.get("path"), data.get("name"), data.get("size")
        if not isinstance(path, str) or not isinstance(name, str) or type(size) is not int:
            continue
        if (
            not path.startswith("downloads/")
            or ".." in path.split("/")
            or len(path) > 1024
            or len(name) > 255
            or size < 0
        ):
            continue
        results.append(DownloadOutcome(path, name, size))
    return tuple(results)


def _control_outcome(value: object) -> ControlOutcome | None:
    if not isinstance(value, dict):
        return None
    data = cast(dict[str, object], value)
    checked, matches, detail = data.get("checked"), data.get("matches"), data.get("detail", "")
    selected = data.get("selected")
    choices = cast(list[object], selected) if isinstance(selected, list) else None
    return ControlOutcome(
        checked=checked if isinstance(checked, bool) else None,
        selected=[value[:500] for value in choices[:50] if isinstance(value, str)]
        if choices is not None
        else None,
        matches=matches if isinstance(matches, bool) else None,
        detail=detail[:300] if isinstance(detail, str) else "",
    )


def _wait_outcome(value: object) -> WaitOutcome | None:
    if not isinstance(value, dict):
        return None
    data = cast(dict[str, object], value)
    if any(type(data.get(key)) is not bool for key in ("matched", "timed_out", "loading")):
        return None
    return WaitOutcome(
        data["matched"] is True,
        data["timed_out"] is True,
        data["loading"] is True,
        str(data.get("detail", ""))[:300],
    )


def download_status_from(value: object) -> tuple[DownloadStatus, ...]:
    """Bound model-visible progress; only a completed state may identify a retained file."""
    if not isinstance(value, list):
        return ()
    rows: list[DownloadStatus] = []
    for item in cast(list[object], value)[:50]:
        if not isinstance(item, dict):
            continue
        data = cast(dict[str, object], item)
        identity, name, state = data.get("id"), data.get("name"), data.get("state")
        received, total = data.get("received", 0), data.get("total", 0)
        if (
            not isinstance(identity, str)
            or not identity
            or len(identity) > 128
            or not isinstance(name, str)
            or len(name) > 255
            or state not in ("progressing", "completed", "failed", "unknown")
            or type(received) is not int
            or received < 0
            or type(total) is not int
            or total < 0
        ):
            continue
        files = _downloads([data["file"]]) if state == "completed" and data.get("file") else ()
        rows.append(
            DownloadStatus(
                identity,
                name,
                state,
                received,
                total,
                files[0] if files else None,
                str(data.get("detail", ""))[:300],
            )
        )
    return tuple(rows)


def _new_tabs(value: object) -> tuple[Tab, ...]:
    if not isinstance(value, list):
        return ()
    tabs: list[Tab] = []
    for item in cast(list[object], value)[:10]:
        if not isinstance(item, dict):
            continue
        row = cast(dict[str, object], item)
        number, url, title, current = (row.get(key) for key in ("tab", "url", "title", "current"))
        if (
            type(number) is int
            and number > 0
            and isinstance(url, str)
            and isinstance(title, str)
            and type(current) is bool
        ):
            tabs.append(Tab(number, url[:2048], title[:500], current))
    return tuple(tabs)


def _dialog_outcome(value: object) -> DialogOutcome | None:
    if not isinstance(value, dict):
        return None
    data = cast(dict[str, object], value)
    identity, kind, message, state = (data.get(key) for key in ("id", "kind", "message", "state"))
    if not isinstance(identity, str) or not 0 < len(identity) <= 128:
        return None
    if not isinstance(message, str) or kind not in ("alert", "confirm", "prompt", "beforeunload"):
        return None
    if state not in ("pending", "accepted", "cancelled", "unknown"):
        return None
    return DialogOutcome(
        identity,
        kind,
        message[:1000],
        state,
    )
