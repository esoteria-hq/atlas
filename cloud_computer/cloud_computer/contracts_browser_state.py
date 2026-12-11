"""Browser observations, verified control/transfer feedback and parked-page outcomes."""

from typing import Literal

from pydantic import Field

from cloud_computer.contracts_base import Contract as _Contract
from cloud_computer.contracts_browser_input import CropBounds

BrowsingRoute = Literal["cloud", "mac"]
"""How the cloud computer reaches sites: the Cloud route or a Mac's connection."""

# What an action did to the page in front, from a probe before it and after the page settled:
# "navigated" (another document is in front), "changed" (the page, its field values, its
# scrolling or a same-site frame moved), "none" (none of those did) or "loading" (a new page
# was still on its way when the page was read).
PageChange = Literal["navigated", "changed", "none", "loading"]


class Challenge(_Contract):
    """What stands in the way on a page: Cloudflare's check (`detail` its title), a CAPTCHA
    (`detail` which one), the page refused (`detail` its HTTP status), an automated-browsing
    block (`bot_wall`), or a standalone sign-in gate (`login_wall`); `route` is where it was
    read."""

    kind: Literal["cloudflare", "captcha", "refused", "bot_wall", "login_wall"]
    detail: str
    route: BrowsingRoute = "cloud"


class HiddenInstructions(_Contract):
    """Visually hidden instructions aimed at an AI found on a page: only the site and how many,
    never the hidden words themselves."""

    site: str = Field(max_length=255)
    count: int = Field(ge=1)


class ParkedField(_Contract):
    label: str
    value: str
    one_line: bool = False


class Parked(_Contract):
    """A page held still with its words, waiting for the user's yes to click `button`."""

    parked_id: str
    url: str
    title: str
    button: str
    fields: list[ParkedField]
    # A JPEG of the page, base64.
    picture: str
    # The words of the page's total line ("Total due today $1,296.00"); "" when none names one.
    total: str = ""


class SendParkedRequest(_Contract):
    """Send a parked page, typing the user's `edits` (field label -> words) in first."""

    parked_id: str
    edits: dict[str, str] = {}
    task_id: str | None = Field(default=None, min_length=1, max_length=128)
    # The session of the run that decided this send at once, in its own step: while that run
    # holds the browser, the send goes in its turn instead of waiting for the run to let go.
    run: str | None = Field(default=None, min_length=1, max_length=128)


class ParkedRequest(_Contract):
    parked_id: str
    task_id: str | None = Field(default=None, min_length=1, max_length=128)


class SendOutcome(_Contract):
    """How a parked send went: sent; changed (a field no longer said what the card showed, so
    nothing was clicked); expired (the page reloaded, closed or waited too long); unknown (it
    was clicked, but the page never settled)."""

    outcome: Literal["sent", "changed", "expired", "unknown"]
    detail: str


class InputOutcome(_Contract):
    value: str = Field(max_length=500)
    matches: bool
    autocomplete: bool = False
    truncated: bool = False


class ControlOutcome(_Contract):
    checked: bool | None = None
    selected: list[str] | None = Field(default=None, max_length=50)
    matches: bool | None = None
    detail: str = Field(default="", max_length=300)


class DownloadOutcome(_Contract):
    # Chrome identifies the file, but does not prove which earlier page action caused it.
    attribution: Literal["unconfirmed"] = "unconfirmed"
    path: str = Field(max_length=1024)
    name: str = Field(max_length=255)
    size: int = Field(ge=0)


class DownloadStatus(_Contract):
    id: str = Field(min_length=1, max_length=128)
    name: str = Field(max_length=255)
    state: Literal["progressing", "completed", "failed", "unknown"]
    received: int = Field(default=0, ge=0)
    total: int = Field(default=0, ge=0)
    file: DownloadOutcome | None = None
    detail: str = Field(default="", max_length=300)


class Downloads(_Contract):
    downloads: list[DownloadStatus] = Field(default_factory=list[DownloadStatus], max_length=50)
    omitted: int = Field(default=0, ge=0)


class WaitOutcome(_Contract):
    matched: bool
    timed_out: bool
    loading: bool
    detail: str = Field(max_length=300)


class Tab(_Contract):
    tab: int
    url: str
    title: str
    current: bool


class DialogOutcome(_Contract):
    id: str = Field(min_length=1, max_length=128)
    kind: Literal["alert", "confirm", "prompt", "beforeunload"]
    message: str = Field(max_length=1000)
    state: Literal["pending", "accepted", "cancelled", "unknown"]


class _PageObservation(_Contract):
    """The document in front: its address, title, snapshot, safety signals and clock."""

    url: str
    title: str
    snapshot: str
    # Something Atlas should know that happened on the way, such as a crashed tab opened again.
    notice: str | None = None
    challenge: Challenge | None = None
    hidden_instructions: HiddenInstructions | None = None
    # The time zone the page's Chrome keeps (not always the user's); None: the machine's own, UTC.
    time_zone: str | None = None


class _PageBrowserState(_PageObservation):
    """Browser-level state attached to a page observation: dialogs, new tabs and downloads."""

    dialog: DialogOutcome | None = None
    new_tabs: list[Tab] = Field(default_factory=list[Tab], max_length=10)
    tab_notice: str | None = Field(default=None, max_length=300)
    download_status: list[DownloadStatus] = Field(
        default_factory=list[DownloadStatus], max_length=50
    )
    download_updates: list[DownloadOutcome] = Field(
        default_factory=list[DownloadOutcome], max_length=20
    )


class Page(_PageBrowserState):
    wait: WaitOutcome | None = None
    input: InputOutcome | None = None
    control: ControlOutcome | None = None
    # What the action did to the page; None for a read, or when the probe couldn't tell.
    change: PageChange | None = None


class Picture(_Contract):
    """What the page in front looks like: a JPEG, base64."""

    url: str
    title: str
    jpeg: str


class BrowserObservation(Picture):
    observation_id: str
    width: int
    height: int


class BrowserCrop(BrowserObservation):
    crop: CropBounds


class Tabs(_Contract):
    tabs: list[Tab]
    page: Page | None = None


class Region(_Contract):
    scope_id: str = Field(max_length=128)
    role: str = Field(max_length=100)
    label: str = Field(max_length=200)


class RegionCatalog(_Contract):
    url: str
    title: str
    regions: list[Region] = Field(default_factory=list[Region], max_length=50)
    omitted: int = Field(ge=0)
    truncated: bool
    source_snapshot_chars: int = Field(ge=0)
    limitation: str = Field(max_length=400)


class RegionRead(_Contract):
    url: str
    title: str
    scope_id: str = Field(max_length=128)
    snapshot: str = Field(max_length=30000)
    revision: str = Field(min_length=64, max_length=64)
    start: int = Field(ge=0)
    next_start: int | None
    characters: int = Field(ge=0)
    truncated: bool
    nodes_limited: bool
    depth_limited: bool
    source_snapshot_chars: int = Field(ge=0)
    limitation: str = Field(max_length=400)


class DiagnosticEntry(_Contract):
    kind: Literal["http", "network", "console", "exception"]
    resource: str = Field(default="", max_length=32)
    status: int | None = Field(default=None, ge=400, le=599)
    level: Literal["", "warning", "error", "assert"] = ""
    error_class: str = Field(default="", max_length=32)
    count: int = Field(default=1, ge=1, le=200)


class BrowserDiagnostics(_Contract):
    available: bool
    source_id: str = Field(default="", max_length=32)
    entries: list[DiagnosticEntry] = Field(default_factory=list[DiagnosticEntry], max_length=50)
    omitted: int = Field(default=0, ge=0)
    limitation: str = Field(max_length=1000)


class RunCodeOutput(_Contract):
    stream: Literal["stdout", "stderr"]
    text: str = Field(max_length=4000)


class RunCodeFailure(_Contract):
    """The failure codes: policy_denied names the blocked call; job_failed is the script's
    own exception; timed_out ran past 30 seconds; limit_exceeded returned too much."""

    code: Literal[
        "invalid_input",
        "policy_denied",
        "limit_exceeded",
        "timed_out",
        "job_failed",
        "worker_failed",
        "page_changed",
        "runtime_unavailable",
    ]
    message: str = Field(max_length=2000)


class RunCodeAnswer(_Contract):
    """What a script returned (`result`, JSON) or why it failed (`error`; the steps before the
    failure already ran), what it logged, and the page as it stands afterwards."""

    page: Page
    result: object = None
    error: RunCodeFailure | None = None
    stdio: list[RunCodeOutput] = Field(default_factory=list[RunCodeOutput], max_length=200)
