"""Every request and answer of the service's API."""

from typing import Annotated, Literal

from pydantic import AfterValidator, Field, SecretStr, field_validator

from cloud_computer import command_secrets
from cloud_computer.contracts_base import (
    Asker as Asker,
)
from cloud_computer.contracts_base import (
    BrowserRequest as BrowserRequest,
)
from cloud_computer.contracts_base import (
    Contract as _Contract,
)
from cloud_computer.contracts_base import ControlState as ControlState
from cloud_computer.contracts_base import ScreenControl as ScreenControl
from cloud_computer.contracts_base import (
    SessionRequest as SessionRequest,
)
from cloud_computer.contracts_base import (
    TaskFolder as TaskFolder,
)
from cloud_computer.contracts_base import (
    Trigger as Trigger,
)
from cloud_computer.contracts_browser_input import (
    BrowserCropRequest as BrowserCropRequest,
)
from cloud_computer.contracts_browser_input import BrowserGestureRequest as BrowserGestureRequest
from cloud_computer.contracts_browser_input import (
    BrowserObserveRequest as BrowserObserveRequest,
)
from cloud_computer.contracts_browser_input import (
    BrowserPixelRequest as BrowserPixelRequest,
)
from cloud_computer.contracts_browser_input import (
    ClickRequest as ClickRequest,
)
from cloud_computer.contracts_browser_input import (
    CropBounds as CropBounds,
)
from cloud_computer.contracts_browser_input import (
    DialogEvidenceRequest as DialogEvidenceRequest,
)
from cloud_computer.contracts_browser_input import (
    DialogRequest as DialogRequest,
)
from cloud_computer.contracts_browser_input import (
    DragRequest as DragRequest,
)
from cloud_computer.contracts_browser_input import (
    ElementRequest as ElementRequest,
)
from cloud_computer.contracts_browser_input import (
    EvidenceRequest as EvidenceRequest,
)
from cloud_computer.contracts_browser_input import HistoryRequest as HistoryRequest
from cloud_computer.contracts_browser_input import NavigateRequest as NavigateRequest
from cloud_computer.contracts_browser_input import ParkRequest as ParkRequest
from cloud_computer.contracts_browser_input import PixelPoint as PixelPoint
from cloud_computer.contracts_browser_input import PressRequest as PressRequest
from cloud_computer.contracts_browser_input import RegionDiscoverRequest as RegionDiscoverRequest
from cloud_computer.contracts_browser_input import RegionReadRequest as RegionReadRequest
from cloud_computer.contracts_browser_input import ResourceRequest as ResourceRequest
from cloud_computer.contracts_browser_input import RunCodeRequest as RunCodeRequest
from cloud_computer.contracts_browser_input import ScrollRequest as ScrollRequest
from cloud_computer.contracts_browser_input import SelectRequest as SelectRequest
from cloud_computer.contracts_browser_input import (
    SnapshotRequest as SnapshotRequest,
)
from cloud_computer.contracts_browser_input import TabsRequest as TabsRequest
from cloud_computer.contracts_browser_input import TypeRequest as TypeRequest
from cloud_computer.contracts_browser_input import (
    UploadRequest as UploadRequest,
)
from cloud_computer.contracts_browser_input import (
    WaitRequest as WaitRequest,
)
from cloud_computer.contracts_browser_state import (
    BrowserCrop as BrowserCrop,
)
from cloud_computer.contracts_browser_state import BrowserDiagnostics as BrowserDiagnostics
from cloud_computer.contracts_browser_state import (
    BrowserObservation as BrowserObservation,
)
from cloud_computer.contracts_browser_state import BrowsingRoute as BrowsingRoute
from cloud_computer.contracts_browser_state import (
    Challenge as Challenge,
)
from cloud_computer.contracts_browser_state import (
    ControlOutcome as ControlOutcome,
)
from cloud_computer.contracts_browser_state import DiagnosticEntry as DiagnosticEntry
from cloud_computer.contracts_browser_state import DialogOutcome as DialogOutcome
from cloud_computer.contracts_browser_state import (
    DownloadOutcome as DownloadOutcome,
)
from cloud_computer.contracts_browser_state import (
    Downloads as Downloads,
)
from cloud_computer.contracts_browser_state import (
    DownloadStatus as DownloadStatus,
)
from cloud_computer.contracts_browser_state import (
    InputOutcome as InputOutcome,
)
from cloud_computer.contracts_browser_state import (
    Page as Page,
)
from cloud_computer.contracts_browser_state import (
    PageChange as PageChange,
)
from cloud_computer.contracts_browser_state import (
    Parked as Parked,
)
from cloud_computer.contracts_browser_state import (
    ParkedField as ParkedField,
)
from cloud_computer.contracts_browser_state import (
    ParkedRequest as ParkedRequest,
)
from cloud_computer.contracts_browser_state import (
    Picture as Picture,
)
from cloud_computer.contracts_browser_state import Region as Region
from cloud_computer.contracts_browser_state import RegionCatalog as RegionCatalog
from cloud_computer.contracts_browser_state import RegionRead as RegionRead
from cloud_computer.contracts_browser_state import RunCodeAnswer as RunCodeAnswer
from cloud_computer.contracts_browser_state import (
    SendOutcome as SendOutcome,
)
from cloud_computer.contracts_browser_state import (
    SendParkedRequest as SendParkedRequest,
)
from cloud_computer.contracts_browser_state import (
    Tab as Tab,
)
from cloud_computer.contracts_browser_state import (
    Tabs as Tabs,
)
from cloud_computer.contracts_browser_state import (
    WaitOutcome as WaitOutcome,
)
from cloud_computer.contracts_egress import EgressAllowlist as EgressAllowlist
from cloud_computer.contracts_egress import ProxyCredentialList as ProxyCredentialList
from cloud_computer.contracts_egress import ProxyCredentialSpec as ProxyCredentialSpec
from cloud_computer.contracts_private_fill import FieldCheck as FieldCheck
from cloud_computer.contracts_private_fill import FieldReceipt as FieldReceipt
from cloud_computer.contracts_private_fill import FillTarget as FillTarget
from cloud_computer.contracts_private_fill import PrivateField as PrivateField
from cloud_computer.contracts_private_fill import PrivateFillReceipt as PrivateFillReceipt
from cloud_computer.contracts_private_fill import PrivateFillRequest as PrivateFillRequest
from cloud_computer.contracts_private_fill import PrivatePreflight as PrivatePreflight
from cloud_computer.contracts_private_fill import (
    PrivatePreflightRequest as PrivatePreflightRequest,
)
from cloud_computer.contracts_teaching import TeachingCapture as TeachingCapture
from cloud_computer.contracts_teaching import TeachingDelete as TeachingDelete
from cloud_computer.contracts_teaching import TeachingRequest as TeachingRequest

type DayCounts = dict[str, dict[str, dict[str, int]]]
"""Challenges met by day (UTC, ISO), then site, then kind."""

type ChallengeOutcome = Literal["attempted", "passed", "handed_over"]
"""What came of a challenge a person is asked to pass: Atlas tried it, Atlas got past it, or the
user was handed the Screen for it with Take over."""

type DayOutcomes = dict[str, dict[str, dict[str, dict[ChallengeOutcome, int]]]]
"""Challenge outcomes by day (UTC, ISO), then site, then kind; each challenge met counts at
most once per outcome."""


class ChallengeCounts(_Contract):
    """Challenges met, by day (UTC, ISO), then site, then kind: in `days` over every route, and
    in `routes` first by the route each was met on; `outcomes` says by route what came of them."""

    days: DayCounts
    routes: dict[BrowsingRoute, DayCounts] = {}
    outcomes: dict[BrowsingRoute, DayOutcomes] = {}


class RouteState(_Contract):
    """The route the cloud computer's browser reaches sites by now: `mac` while a Mac's tunnel
    is attached, `cloud` otherwise."""

    route: BrowsingRoute


class ScreenshotRequest(SessionRequest):
    """A requested screenshot: the task's Screen, or with `whole_page` the whole web page in
    front of its browser, beyond what the window shows."""

    whole_page: bool = False


class SearchRequest(BrowserRequest):
    """Search the page in front for `pattern` (browser-use's search_page)."""

    pattern: str = Field(min_length=1, max_length=500)
    regex: bool = False
    case_sensitive: bool = False
    scope: str | None = Field(default=None, max_length=500)
    most: int = Field(default=25, ge=1, le=100)


class FindRequest(BrowserRequest):
    """The elements a CSS selector finds in the page in front (browser-use's find_elements)."""

    selector: str = Field(min_length=1, max_length=500)
    attributes: list[str] | None = Field(default=None, max_length=20)
    most: int = Field(default=50, ge=1, le=200)


class Found(_Contract):
    """What a search, a find or a dropdown's options read, in browser-use's own words."""

    text: str


class ReadRequest(BrowserRequest):
    """Read the page in front from character `start`, one structure-aware chunk at a time."""

    start: int = Field(default=0, ge=0)


class PageText(_Contract):
    """The page in front as clean Markdown, its links kept (browser-use's page reader): the
    chunk from `start`, headings and tables kept whole, a table's header repeated in the next
    chunk; `next_start` reads on when there is more."""

    url: str
    title: str
    markdown: str
    chunk: int = 1
    chunks: int = 1
    next_start: int | None = None


class PictureRequest(BrowserRequest):
    """A picture of the page in front; `numbered` draws each element Atlas can act on in a box
    with its number, as browser-use's vision mode does."""

    numbered: bool = False


class PagePdfRequest(SessionRequest):
    """The page in front of the task's browser, printed to a PDF."""

    landscape: bool = False


class BillingAddress(_Contract):
    line1: str = Field(max_length=200)
    line2: str = Field(default="", max_length=200)
    city: str = Field(max_length=100)
    region: str = Field(default="", max_length=100)
    postal_code: str = Field(max_length=20)
    country: str = Field(max_length=60)


class CheckoutCard(_Contract):
    """A one-time card for one checkout. Its number and CVC stay secret in every text form of
    the request; the service types them and drops them (docs/adr/
    2026-10-12-card-numbers-go-from-the-server-to-the-checkout-never-to-the-model.md)."""

    number: SecretStr = Field(min_length=12, max_length=19)
    expiry_month: int = Field(ge=1, le=12)
    expiry_year: int = Field(ge=2000, le=2099)
    cvc: SecretStr = Field(min_length=3, max_length=4)
    name: str = Field(default="", max_length=200)
    billing_address: BillingAddress | None = None

    @field_validator("number", "cvc")
    @classmethod
    def _digits(cls, value: SecretStr) -> SecretStr:
        if not (value.get_secret_value().isascii() and value.get_secret_value().isdigit()):
            raise ValueError("must be digits only")
        return value


class FillAndPayRequest(ElementRequest):
    """Pay at the checkout whose pay button is `ref`, if it still matches `expected_evidence`
    (the digest `/browser/evidence` gave of that button when the checkout was recorded)."""

    card: CheckoutCard


class CheckoutOutcome(_Contract):
    """How paying went: confirmed (the site said so), declined (`detail` is the site's words),
    unknown (Atlas clicked pay, but the site didn't say), or take_over (nothing was typed or
    clicked: the card fields weren't found, or the page changed since it was recorded). `page`
    and `picture` (a JPEG, base64) show the page afterwards, once no card field holds a value;
    `picture` only when no protected field holds one at all (a code the private fill typed)."""

    outcome: Literal["confirmed", "declined", "unknown", "take_over"]
    detail: str
    page: Page | None = None
    picture: str | None = None


class RunRequest(SessionRequest):
    """A command for the terminal, given up on after `timeout` seconds (one hour at most).
    A command naming its task folder starts there, with `HOME` the home folder, and always has the
    user's CLI logins (`cli_logins.py`); for one naming none (an engine on an older release),
    `cli_logins` asks for them."""

    command: str
    timeout: int = Field(default=120, ge=1, le=3600)
    cli_logins: bool = False
    secrets: dict[str, str] = Field(default_factory=dict[str, str], repr=False)
    proxy_credentials: ProxyCredentialList = Field(
        default_factory=list[ProxyCredentialSpec], repr=False
    )
    egress_allowlist: EgressAllowlist = None

    @field_validator("secrets")
    @classmethod
    def _secrets(cls, secrets: dict[str, str]) -> dict[str, str]:
        return command_secrets.checked(secrets)


class Command(_Contract):
    """How a command went: its exit code (None when it was killed), its output (both streams, as
    they came, the first 1 MB of it), and whether it timed out, was stopped or was cut."""

    exit_code: int | None
    output: str
    timed_out: bool
    stopped: bool
    cut: bool


class ManagedRunRequest(RunRequest):
    """A command kept by `command_id`; `watch` saves the first output line holding it in the
    command's receipt (`ManagedCommand.watched`). A watch is plain text, matched in any case,
    with `|` between alternatives ("Listening on|ERROR"); never a pattern, so no command's output
    can make matching it slow."""

    command_id: str = Field(min_length=1, max_length=256)
    watch: str | None = Field(default=None, min_length=1, max_length=200)

    @field_validator("watch")
    @classmethod
    def _plain_text(cls, watch: str | None) -> str | None:
        if watch is not None and not any(each.strip() for each in watch.split("|")):
            raise ValueError("watch needs some text to look for")
        if watch is not None and any(not each.isprintable() for each in watch):
            raise ValueError("watch is one line of plain text")
        return watch


class CommandStatusRequest(SessionRequest):
    command_id: str = Field(min_length=1, max_length=256)


class ManagedCommand(Command):
    """A kept command's receipt; `watched` is the first output line its `watch` matched."""

    command_id: str
    status: Literal["running", "completed", "failed", "stopped", "unknown"]
    watched: str | None = None


class TerminalStopRequest(SessionRequest):
    """Stop the session's running commands, or only the managed command `command_id`."""

    command_id: str | None = Field(default=None, min_length=1, max_length=256)


class FileRequest(_Contract):
    """A file on the cloud computer, by its full path."""

    path: str
    task_id: str | None = Field(default=None, min_length=1, max_length=128)
    epoch: int | None = Field(default=None, ge=0, le=2147483647)
    folder: TaskFolder = None
    expected_digest: str | None = None


class FileInfo(_Contract):
    name: str
    size: int
    digest: str


class FileLinesRequest(SessionRequest):
    """Lines of a text file (`work/…` or `downloads/…`), from line `offset` (from 1)."""

    path: str
    offset: int = Field(default=1, ge=1)
    limit: int = Field(default=2_000, ge=1, le=2_000)


class FileLines(_Contract):
    """The lines read, from line `first`, and how many lines the file has."""

    path: str
    first: int
    lines: list[str]
    total_lines: int


class FileSearchRequest(SessionRequest):
    """A search under `path`: contents by a regular expression, or files by a name's glob."""

    path: str
    pattern: str
    target: Literal["content", "files"] = "content"
    file_glob: str | None = None
    context: int = Field(default=0, ge=0, le=10)
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=50, ge=1, le=200)


class FileMatch(_Contract):
    """One place a search matched: its file, its first line, and its lines (`N:` matched, `N-`
    around it)."""

    path: str
    line: int
    lines: str


class FileSearch(_Contract):
    """How many places matched (or files, by name), the ones asked for, and per file how many."""

    total: int
    matches: list[FileMatch]
    files: list[str]
    counts: dict[str, int] = {}
    # More places matched than a search counts (1,000): `total` is a floor.
    capped: bool = False


class FileWriteRequest(SessionRequest):
    """Write a file whole."""

    path: str
    content: str = Field(max_length=5_000_000)
    expected_digest: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class FileWritten(_Contract):
    path: str
    bytes: int
    created: bool


class FileDeleteRequest(SessionRequest):
    """Delete a file or folder: it moves to the trash, kept 30 days."""

    path: str


class FileDeleted(_Contract):
    path: str


class FileUploadRequest(SessionRequest):
    """A chunk of a new file from elsewhere (the user's Mac), any bytes, all of one file in order:
    `offset` 0 starts it, and the chunk that `end`s it puts it in place, never over a file
    already there."""

    path: str
    content_base64: str = Field(max_length=6_000_000)
    offset: int = Field(ge=0)
    end: bool


class FileUploaded(_Contract):
    path: str
    bytes: int
    done: bool


class FilePatchRequest(SessionRequest):
    """Replace `old_string` with `new_string` in a text file."""

    path: str
    old_string: str
    new_string: str
    replace_all: bool = False


class FilePatched(_Contract):
    """How many places were replaced, and the change as a unified diff."""

    path: str
    replaced: int
    diff: str


class ScreenTicket(_Contract):
    """Opens the Screen's socket once, for a short while."""

    ticket: str


class Refusal(_Contract):
    error: str


class BrowserSurfaceRefusal(Refusal):
    """A native observation refused before capture because Chrome owns the surface."""

    surface: Literal["browser"] = "browser"


class FilledFieldsRefusal(Refusal):
    """A page holding a filled credential or payment field Atlas didn't type, told apart from
    the other refusals: no approval or retry lets Atlas on with it, only the user on the
    Screen."""

    fields: Literal["filled"] = "filled"


class NameTakenRefusal(Refusal):
    """An upload refused because a file already has its path, told apart from the other
    refusals so the engine can try the next name. An engine on 0.1.10 reads it by its words
    ("is already there"), which the service keeps."""

    name: Literal["taken"] = "taken"


class Busy(Refusal):
    """Another session holds the browser: ask again, keeping your place in line."""

    waiting: bool = True


class Released(_Contract):
    """The session let go of the browser."""


class ActivityAnswer(_Contract):
    """What the machine broker hears: the release the service runs, and the seconds since
    anything last used the cloud computer (0 while something does)."""

    release: str
    idle_for: float
    sleeping: bool = False


class PrepareSleepRequest(_Contract):
    idle_for: float = Field(ge=0, le=3600, allow_inf_nan=False)
    mode: Literal["stop", "hibernate"] = "stop"
    operation_id: str = Field(default="", pattern=r"^(?:[a-f0-9]{32})?$")


class SleepPrepared(_Contract):
    prepared: bool
    mode: Literal["stop", "hibernate"] = "stop"
    operation_id: str = ""


class MachineReleased(_Contract):
    released: Literal[True] = True


class RecoveryTask(_Contract):
    task_id: str = Field(min_length=1, max_length=128)
    session_id: str = ""
    epoch: int = Field(ge=0)
    state: Literal["retained", "stopped", "deleted"]
    active: bool = False


class MachineRecovery(_Contract):
    operation_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    tasks: list[RecoveryTask] = Field(max_length=4096)


class RestorePlan(MachineRecovery):
    """What a cold restore applies to the data disk: the current authority of each task."""


class RecoveryStatus(_Contract):
    operation_id: str = ""
    phase: Literal["awake", "prepared", "updating", "reconciling", "failed"] = "awake"
    mode: Literal["stop", "hibernate"] = "stop"
    restore: Literal["memory", "cold", "cancelled", "unknown"] = "unknown"
    task_ids: list[str] = Field(default_factory=list)
    reason: str = ""


class TaskSelection(_Contract):
    task_id: str | None = Field(default=None, min_length=1, max_length=128)


class HandBack(TaskSelection):
    """The user gives the task back. `declined`: they skipped the step Atlas asked for (a
    Skip), and control returns without checking the page: every read,
    picture and input checks the page itself as it asks."""

    declined: bool = False


class ScreenTicketRequest(TaskSelection):
    wake: bool = True
    session_id: str | None = None
    trigger: Literal["chat", "compose", "job", "event"] | None = None


type NativeApp = Literal["terminal", "editor", "document", "spreadsheet", "files"]


class ComputerOpenRequest(SessionRequest):
    app: NativeApp
    path: str | None = None


class ComputerObservation(_Contract):
    observation_id: str
    window_class: str
    width: int
    height: int
    jpeg_base64: str


class ComputerActionRequest(SessionRequest):
    observation_id: str = Field(min_length=1, max_length=128)
    action: Literal["click", "double_click", "right_click", "drag", "type", "key", "scroll"]
    x: int | None = Field(default=None, ge=0, lt=1920)
    y: int | None = Field(default=None, ge=0, lt=1200)
    text: str | None = Field(default=None, max_length=10000)
    key: str | None = Field(default=None, max_length=80)
    direction: Literal["up", "down", "left", "right"] | None = None
    to_x: int | None = Field(default=None, ge=0, lt=1920)
    to_y: int | None = Field(default=None, ge=0, lt=1200)


class BrowserEvidence(_Contract):
    digest: str
    context: dict[str, object]


class TaskLease(_Contract):
    task_id: str = Field(min_length=1, max_length=128)
    epoch: int = Field(ge=0, le=2147483647)
    browser_only: bool = False


class TaskHeartbeatResult(_Contract):
    rejected: list[str]


class TaskHeartbeatRequest(_Contract):
    tasks: list[TaskLease] = Field(max_length=128)


class TaskClaimRequest(_Contract):
    session_id: str
    trigger: Trigger
    task_id: str = Field(min_length=1, max_length=128)
    epoch: int = Field(ge=0, le=2147483647)
    browser_only: bool = False


class StoragePolicyRequest(_Contract):
    project_bytes: int = Field(ge=1, le=100 * 1024**3)
    free_bytes: int = Field(ge=1)


class StorageStatus(_Contract):
    used_bytes: int
    limit_bytes: int
    warning: bool


def _folder_name(name: str) -> str:
    if name in (".", "..") or name.startswith(".") or "/" in name or "\0" in name:
        raise ValueError("A folder's name is one name, not hidden and never `.` or `..`.")
    return name


type FolderName = Annotated[str, Field(min_length=1, max_length=200), AfterValidator(_folder_name)]


class MovingTask(_Contract):
    """A task the engine knows: the task whose old folder is `/data/tasks/<sha256 of task_id>`,
    and the name of its folder in `~/earlier/` (its chat's title)."""

    task_id: str = Field(min_length=1, max_length=128)
    name: FolderName


class MovingProject(_Contract):
    """A Project the engine knows: its old folder `/data/projects/<id>` and its name, which names
    its folder at the home folder's top."""

    id: FolderName
    name: FolderName


class MoveList(_Contract):
    """What the engine knows of the old folders, sent the first time it meets the cloud computer
    on this release (`moving_in.py`)."""

    tasks: list[MovingTask] = Field(max_length=200_000)
    projects: list[MovingProject] = Field(max_length=10_000)


class MovedSkill(_Contract):
    """A skill package found in a moved Project folder: each file by its path in the package,
    base64."""

    files: dict[str, str]


class MovedIn(_Contract):
    """The old folders are in the home folder, by this move list or an earlier one; the skills
    found in the moved Project folders, for the engine to keep as the user's own, where each
    Project moved (its folder relative to the home folder, by its id), and the ids of the list's
    tasks whose old folders moved (any other task's `work/` is in its task folder)."""

    skills: list[MovedSkill]
    projects: dict[str, str] = {}
    tasks: list[str] = []


type CaptureState = Literal["running", "paused", "completed", "partial", "failed"]


class CaptureResult(_Contract):
    epoch: int | None = None
    status: CaptureState
    path: str | None = None
    size: int = 0
    digest: str | None = None
    partial: bool = False
    detail: str | None = None
    control: ControlState | None = None


class RecordingRequest(SessionRequest):
    recording_id: str = Field(min_length=1, max_length=128)
    seconds: int = Field(default=10, ge=1, le=120)


class RecordingStatusRequest(SessionRequest):
    recording_id: str = Field(min_length=1, max_length=128)


class RepositoryEntry(_Contract):
    path: str = Field(min_length=1, max_length=4096)
    mode: Literal["100644", "100755", "120000", "160000"]
    sha: str = ""
    content: str = Field(default="", max_length=47_000_000)


class RepositoryRequest(SessionRequest):
    action: Literal["checkout", "export"]
    checkout_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    path: str
    entries: list[RepositoryEntry] = Field(default_factory=list[RepositoryEntry], max_length=10000)
    tree: str = ""


class RepositoryResult(_Contract):
    tree: str
    path: str | None = None
    digest: str | None = None


class FeedReadRequest(_Contract):
    """An anonymous public feed read bound to an active task execution."""

    session_id: str
    trigger: Trigger
    folder: TaskFolder = None

    task_id: str = Field(min_length=1, max_length=128)
    epoch: int = Field(ge=0, le=2147483647)
    url: str = Field(min_length=1, max_length=2048)
    etag: str | None = Field(default=None, max_length=1024)
    last_modified: str | None = Field(default=None, max_length=1024)


class FeedEntry(_Contract):
    id: str = Field(max_length=2048)
    url: str | None = Field(default=None, max_length=2048)
    title: str = Field(max_length=1000)
    text: str = Field(max_length=8000)
    published_at: str | None = Field(default=None, max_length=100)
    updated_at: str | None = Field(default=None, max_length=100)


class FeedPage(_Contract):
    url: str = Field(max_length=2048)
    title: str = Field(default="", max_length=1000)
    entries: list[FeedEntry] = Field(default_factory=list[FeedEntry], max_length=100)
    unchanged: bool = False
    truncated: bool = False
    observed_at: str
    etag: str | None = Field(default=None, max_length=1024)
    last_modified: str | None = Field(default=None, max_length=1024)
