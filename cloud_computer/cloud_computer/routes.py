"""Every HTTP route the service serves, declared once: its method, its request and answer models,
and what the guard does with it. The guard reads nothing else about a route, and serves no route
this table leaves out; `python -m cloud_computer.wire` publishes it to the engine as `wire.json`."""

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel

from cloud_computer import contracts as c
from cloud_computer import contracts_coding as coding
from cloud_computer import contracts_password_managers as managers

type Asleep = Literal["refused", "served", "revoked"]
type Passive = Literal["never", "always", "unless_waking"]
type Lease = Literal["none", "task", "artifact", "retained", "parked", "parked_send"]
type Surface = Literal["none", "browser"]
type Control = Literal["none", "reads", "acts"]
type Lands = Literal["page", "target", "move"]
type Pace = Literal["none", "paced", "opens_a_page"]


@dataclass(frozen=True)
class Route:
    """One route. The defaults are a plain request: refused while asleep, counted as use, under
    its task's lease, served straight by its handler."""

    path: str
    request: type[BaseModel] | None
    # Every model the route answers with on success; none when it answers bytes.
    answers: tuple[type[BaseModel], ...]
    method: Literal["GET", "POST"] = "POST"
    # While the machine sleeps: refused (503), served (the broker's; never counted as use), or
    # served by held revocation (a stopped or deleted task loses its authority).
    asleep: Asleep = "refused"
    # Whether it leaves the machine idle: never, always, or unless its body asks to wake it.
    passive: Passive = "never"
    # The task lease its body is checked against before anything else runs.
    lease: Lease = "task"
    # The whole body is checked against `request` before the lease: a malformed one is refused
    # without touching the task's execution.
    checked_first: bool = False
    # It writes the task's files, so file holds are refreshed first.
    writes_files: bool = False
    # `browser`: served with the task's browser selected (made if need be), else straight.
    surface: Surface = "none"
    # The selection restores the task's browser, and sign-ins are saved after the answer.
    restores_browser: bool = False
    saves_sign_ins: bool = False
    # It takes the session's turn on the browser, refused while the user has control.
    takes_turn: bool = False
    # Under the browser's control (the automation epoch, the mutex and the task's fence):
    # `reads` never types, clicks, presses or submits; `acts` is input on its site, which a site
    # the user holds with Take over refuses.
    control: Control = "none"
    # The address an `acts` route acts on: the page in front, the address it opens, or where
    # going back, forward or refreshing lands.
    lands: Lands = "page"
    # LinkedIn's pace: none, paced, or paced and counted as a page opened.
    linkedin: Pace = "none"
    # For the engine: it may have sent a sign-in its email (opening a page counts).
    acts_on_page: bool = False
    # For the engine: a server failure may hide an effect, so the outcome is checked first.
    may_have_acted: bool = False
    # For the engine: refused with a 409, the task still belongs on the Screen for Take over.
    screen_on_refusal: bool = False


def _browser(
    path: str,
    request: type[BaseModel],
    answer: type[BaseModel],
    *,
    control: Control = "acts",
    checked_first: bool = False,
    lands: Lands = "page",
    linkedin: Pace = "none",
    acts_on_page: bool = False,
    may_have_acted: bool = False,
    screen_on_refusal: bool = False,
) -> Route:
    """A route on the task's browser, taking the session's turn. Input unless declared `reads`:
    a new browser route is kept off a site the user holds until it says it only reads."""
    return Route(
        path,
        request,
        (answer,),
        checked_first=checked_first,
        surface="browser",
        restores_browser=True,
        saves_sign_ins=True,
        takes_turn=True,
        control=control,
        lands=lands,
        linkedin=linkedin,
        acts_on_page=acts_on_page,
        may_have_acted=may_have_acted,
        screen_on_refusal=screen_on_refusal,
    )


def _reads(
    path: str, request: type[BaseModel], answer: type[BaseModel], *, checked_first: bool = False
) -> Route:
    return _browser(path, request, answer, control="reads", checked_first=checked_first)


def _acts(
    path: str,
    request: type[BaseModel],
    answer: type[BaseModel] = c.Page,
    *,
    checked_first: bool = False,
    linkedin: Pace = "none",
) -> Route:
    """An input on the page in front, which may have sent a sign-in its email and whose server
    failure may hide what it did."""
    return _browser(
        path,
        request,
        answer,
        checked_first=checked_first,
        linkedin=linkedin,
        acts_on_page=True,
        may_have_acted=True,
    )


def _computer(
    path: str,
    request: type[BaseModel],
    answer: type[BaseModel],
    *,
    control: Control,
    screen_on_refusal: bool = False,
) -> Route:
    """A route on the task's display, under the browser's control unless it is a capture, which
    takes control itself (captures.py)."""
    return Route(
        path,
        request,
        (answer,),
        surface="browser",
        control=control,
        screen_on_refusal=screen_on_refusal,
    )


def _machine(
    path: str,
    request: type[BaseModel] | None,
    *answers: type[BaseModel],
    method: Literal["GET", "POST"] = "POST",
) -> Route:
    """What the machine broker and admins ask: served while asleep, never counted as use."""
    return Route(
        path,
        request,
        answers,
        method=method,
        asleep="served",
        lease="task" if method == "POST" else "none",
    )


_BROWSER_READS = (
    _reads("/browser/observe", c.BrowserObserveRequest, c.BrowserObservation, checked_first=True),
    _reads("/browser/crop", c.BrowserCropRequest, c.BrowserCrop, checked_first=True),
    _reads("/browser/pixel-evidence", c.BrowserPixelRequest, c.BrowserEvidence, checked_first=True),
    _reads(
        "/browser/gesture-evidence",
        c.BrowserGestureRequest,
        c.BrowserEvidence,
        checked_first=True,
    ),
    _reads("/browser/evidence", c.EvidenceRequest, c.BrowserEvidence),
    _reads("/browser/resource-evidence", c.ResourceRequest, c.BrowserEvidence, checked_first=True),
    _reads("/browser/dialog-evidence", c.DialogEvidenceRequest, c.BrowserEvidence),
    _reads("/browser/diagnostics", c.SessionRequest, c.BrowserDiagnostics, checked_first=True),
    _reads("/browser/regions", c.RegionDiscoverRequest, c.RegionCatalog, checked_first=True),
    _reads("/browser/read-region", c.RegionReadRequest, c.RegionRead, checked_first=True),
    _reads("/browser/wait", c.WaitRequest, c.Page),
    _reads("/browser/snapshot", c.SnapshotRequest, c.Page),
    _reads("/browser/picture", c.PictureRequest, c.Picture),
    _reads("/browser/search", c.SearchRequest, c.Found),
    _reads("/browser/find", c.FindRequest, c.Found),
    _reads("/browser/options", c.ElementRequest, c.Found),
    _reads("/browser/read", c.ReadRequest, c.PageText),
    # Scrolling reads, but LinkedIn paces it as it paces any use of a page.
    _browser("/browser/scroll", c.ScrollRequest, c.Page, control="reads", linkedin="paced"),
    _reads("/browser/tabs", c.TabsRequest, c.Tabs),
    _reads("/browser/fill-private/preflight", c.PrivatePreflightRequest, c.PrivatePreflight),
    _reads("/browser/password-managers", c.BrowserRequest, managers.PasswordManagers),
    _reads(
        "/browser/password-managers/connect",
        managers.ManagerConnectRequest,
        managers.ManagerStatus,
    ),
)

_BROWSER_INPUTS = (
    # Opening an address or going back may send a sign-in its email, but only reads: a page that
    # can't be opened is answered with why (a 502), which the model is told as it is.
    _browser(
        "/browser/navigate",
        c.NavigateRequest,
        c.Page,
        lands="target",
        linkedin="opens_a_page",
        acts_on_page=True,
        screen_on_refusal=True,
    ),
    _browser(
        "/browser/back",
        c.BrowserRequest,
        c.Page,
        lands="move",
        linkedin="opens_a_page",
        acts_on_page=True,
    ),
    _browser(
        "/browser/history",
        c.HistoryRequest,
        c.Page,
        lands="move",
        linkedin="opens_a_page",
        acts_on_page=True,
        may_have_acted=True,
    ),
    _acts("/browser/click", c.ClickRequest, linkedin="opens_a_page"),
    _acts(
        "/browser/click-pixel", c.BrowserPixelRequest, checked_first=True, linkedin="opens_a_page"
    ),
    _acts("/browser/press", c.PressRequest, linkedin="opens_a_page"),
    # A script opens as many pages as it likes; it counts as one, and only pages it opens count.
    _acts("/browser/run-code", c.RunCodeRequest, c.RunCodeAnswer, linkedin="opens_a_page"),
    _acts("/browser/drag", c.DragRequest),
    _acts("/browser/type", c.TypeRequest, linkedin="paced"),
    _acts("/browser/select", c.SelectRequest, linkedin="paced"),
    _acts("/browser/upload", c.UploadRequest, linkedin="paced"),
    _acts("/browser/drag-pixel", c.BrowserGestureRequest, checked_first=True, linkedin="paced"),
    _acts("/browser/fill-private", c.PrivateFillRequest, c.PrivateFillReceipt, linkedin="paced"),
    _acts("/browser/password-managers/fill", managers.ManagerFillRequest, managers.ManagerFill),
    _browser("/browser/dialog", c.DialogRequest, c.Page, may_have_acted=True),
    _browser(
        "/browser/fetch-file",
        c.ResourceRequest,
        c.Page,
        checked_first=True,
        linkedin="paced",
        may_have_acted=True,
    ),
    _browser("/browser/fill-and-pay", c.FillAndPayRequest, c.CheckoutOutcome, may_have_acted=True),
    _browser("/browser/park", c.ParkRequest, c.Parked),
)

_PARKED = (
    # The user deciding a page its task parked, while that task waits for them.
    Route(
        "/browser/release",
        c.BrowserRequest,
        (c.Released,),
        surface="browser",
        saves_sign_ins=True,
    ),
    Route(
        "/parked/send",
        c.SendParkedRequest,
        (c.SendOutcome,),
        lease="parked_send",
        surface="browser",
        restores_browser=True,
        saves_sign_ins=True,
        control="acts",
    ),
    *(
        Route(
            path,
            c.ParkedRequest,
            (c.Released,),
            lease="parked",
            surface="browser",
            restores_browser=True,
            saves_sign_ins=True,
        )
        for path in ("/parked/release", "/parked/show")
    ),
)

_COMPUTER = (
    # Opening an app is refused with a 409 on a protected page, which still belongs on the Screen.
    _computer(
        "/computer/open",
        c.ComputerOpenRequest,
        c.ManagedCommand,
        control="reads",
        screen_on_refusal=True,
    ),
    _computer("/computer/observe", c.SessionRequest, c.ComputerObservation, control="reads"),
    Route(
        "/computer/action",
        c.ComputerActionRequest,
        (c.Released,),
        surface="browser",
        control="acts",
        may_have_acted=True,
    ),
    _computer("/computer/screenshot", c.ScreenshotRequest, c.CaptureResult, control="none"),
    _computer("/computer/page-pdf", c.PagePdfRequest, c.CaptureResult, control="none"),
    _computer("/computer/record", c.RecordingRequest, c.CaptureResult, control="reads"),
    _computer(
        "/computer/record/resume", c.RecordingStatusRequest, c.CaptureResult, control="reads"
    ),
    # A recording's status and its stop outlast the task's lease, and need no browser.
    *(
        Route(path, c.RecordingStatusRequest, (c.CaptureResult,), lease="retained")
        for path in ("/computer/record/status", "/computer/record/stop")
    ),
)

_SCREEN = (
    Route(
        "/screen/ticket",
        c.ScreenTicketRequest,
        (c.ScreenTicket,),
        passive="unless_waking",
        lease="none",
        surface="browser",
    ),
    Route("/screen/control", None, (c.ControlState,), method="GET", passive="always", lease="none"),
    Route("/screen/take-over", c.TaskSelection, (c.ControlState,), lease="none"),
    Route("/screen/hand-back", c.HandBack, (c.ControlState,), lease="none"),
    *(
        Route(path, request, (answer,), lease="none", surface="browser")
        for path, request, answer in (
            ("/screen/teaching/start", c.TeachingRequest, c.TeachingCapture),
            ("/screen/teaching/status", c.TeachingRequest, c.TeachingCapture),
            ("/screen/teaching/finish", c.TeachingRequest, c.TeachingCapture),
            ("/screen/teaching/delete", c.TeachingDelete, c.Released),
        )
    ),
)

_TASKS = (
    Route("/tasks/claim", c.TaskClaimRequest, (c.Released,), lease="none"),
    Route("/tasks/heartbeat", c.TaskHeartbeatRequest, (c.TaskHeartbeatResult,), lease="none"),
    Route("/tasks/stop", c.TaskClaimRequest, (c.Released,), asleep="revoked", lease="none"),
    Route("/tasks/delete", c.TaskClaimRequest, (c.Released,), asleep="revoked", lease="none"),
)

_MACHINE = (
    _machine("/machine/quiesce", None, c.Released),
    _machine("/machine/prepare-sleep", c.PrepareSleepRequest, c.SleepPrepared),
    _machine("/machine/resume", None, c.MachineReleased, c.RecoveryStatus),
    _machine("/machine/recovery", None, c.RecoveryStatus, method="GET"),
    _machine("/machine/reconcile", c.MachineRecovery, c.RecoveryStatus),
    _machine("/activity", None, c.ActivityAnswer, method="GET"),
    _machine("/challenges", None, c.ChallengeCounts, method="GET"),
    _machine("/browsing-route", None, c.RouteState, method="GET"),
)

_TERMINAL_AND_FILES = (
    Route("/terminal/start", c.ManagedRunRequest, (c.ManagedCommand,), may_have_acted=True),
    Route(
        "/terminal/status",
        c.CommandStatusRequest,
        (c.ManagedCommand,),
        lease="artifact",
        may_have_acted=True,
    ),
    Route("/terminal/run", c.RunRequest, (c.Command,), may_have_acted=True),
    Route("/terminal/stop", c.TerminalStopRequest, (c.Released,)),
    # What a task saved stays readable once its lease has gone.
    Route("/downloads/status", c.SessionRequest, (c.Downloads,), lease="artifact"),
    Route("/files/info", c.FileRequest, (c.FileInfo,), lease="artifact"),
    Route("/files/read", c.FileRequest, (), lease="artifact"),
    Route("/files/lines", c.FileLinesRequest, (c.FileLines,)),
    Route("/files/search", c.FileSearchRequest, (c.FileSearch,)),
    *(
        Route(path, request, (answer,), writes_files=True)
        for path, request, answer in (
            ("/files/write", c.FileWriteRequest, c.FileWritten),
            ("/files/patch", c.FilePatchRequest, c.FilePatched),
            ("/files/upload", c.FileUploadRequest, c.FileUploaded),
            ("/files/delete", c.FileDeleteRequest, c.FileDeleted),
        )
    ),
    Route("/home/move-in", c.MoveList, (c.MovedIn,)),
    Route("/repositories/work", c.RepositoryRequest, (c.RepositoryResult,)),
    Route("/feeds/read", c.FeedReadRequest, (c.FeedPage,)),
    Route("/storage/configure", c.StoragePolicyRequest, (c.Released,)),
    Route("/storage", None, (c.StorageStatus,), method="GET", lease="none"),
)

# Coding jobs (`coding_jobs.py`): a job's receipt and transcript stay readable once its lease
# has gone, as a command's do. A cancel, and the read of the job's own files (its Work branch
# bundle and artifacts, taken at its end), need no lease at all, as a task's Stop doesn't: the job
# runs on its own past its task's turn, and the engine must reach it whatever that task's lease
# (lapsed, stopped, or behind a later execution); the job's owner is still checked.
_CODING = (
    Route("/coding/start", coding.CodingJobStart, (coding.CodingJob,), may_have_acted=True),
    Route("/coding/status", coding.CodingJobRequest, (coding.CodingJob,), lease="artifact"),
    Route(
        "/coding/transcript",
        coding.CodingJobRequest,
        (coding.CodingTranscript,),
        lease="artifact",
    ),
    Route("/coding/dump", coding.CodingJobRequest, (coding.CodingDump,), writes_files=True),
    Route("/coding/file", coding.CodingJobFile, (), lease="none"),
    Route("/coding/reply", coding.CodingJobReply, (coding.CodingJob,), may_have_acted=True),
    Route("/coding/cancel", coding.CodingJobRequest, (coding.CodingJob,), lease="none"),
    Route("/coding/sign-in", coding.CodingSignIn, (c.ManagedCommand,), may_have_acted=True),
)

ROUTES: dict[str, Route] = {
    route.path: route
    for route in (
        *_BROWSER_READS,
        *_BROWSER_INPUTS,
        *_PARKED,
        *_COMPUTER,
        *_SCREEN,
        *_TASKS,
        *_MACHINE,
        *_TERMINAL_AND_FILES,
        *_CODING,
    )
}

# What a request the service refuses is answered with, on any route: the service's own refusals,
# and FastAPI's (`detail`) for a body it can't read, a route it doesn't have or a wrong method.
REFUSALS: tuple[type[BaseModel], ...] = (
    c.Refusal,
    c.Busy,
    c.BrowserSurfaceRefusal,
    c.FilledFieldsRefusal,
)
