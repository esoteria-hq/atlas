"""WS /device: the device line's frames, a Device → the engine and back, and each ask's params and
result (docs/adr/2026-10-10-the-server-asks-the-reps-mac-over-a-line-the-mac-opens.md)."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.apple_mail import (
    MailAccountsParams,
    MailAccountsResult,
    MailDraftParams,
    MailDraftResult,
    MailReadParams,
    MailReadResult,
    MailSearchParams,
    MailSearchResult,
)
from atlas.api.contracts.canvases import CanvasRenderParams, CanvasRenderResult
from atlas.api.contracts.code_tools import (
    CodeEditParams,
    CodeEditResult,
    CodeGitContextParams,
    CodeGitContextResult,
    CodeGlobParams,
    CodeGlobResult,
    CodeGrepParams,
    CodeGrepResult,
    CodeReadParams,
    CodeReadResult,
    CodeShellCheckParams,
    CodeShellParams,
    CodeShellResult,
    CodeShellStopParams,
    CodeShellStopResult,
    CodeWriteParams,
    CodeWriteResult,
)
from atlas.api.contracts.coding_tool_setup import CodingToolsReadParams, CodingToolsReadResult
from atlas.api.contracts.imessage import (
    ImessageActivityParams,
    ImessageActivityResult,
    ImessageAttachmentParams,
    ImessageAttachmentResult,
    ImessageChatsParams,
    ImessageChatsResult,
    ImessageReadParams,
    ImessageReadResult,
    ImessageSearchParams,
    ImessageSearchResult,
    ImessageSendParams,
    ImessageSendResult,
    ImessageStageParams,
    ImessageStageResult,
)
from atlas.api.contracts.mac_apps import (
    AppActed,
    AppsActionParams,
    AppsClickParams,
    AppsDragParams,
    AppsFocusParams,
    AppsFocusResult,
    AppsKeyParams,
    AppsListParams,
    AppsListResult,
    AppsMoveParams,
    AppsPermissionsParams,
    AppsPermissionsResult,
    AppsResolveParams,
    AppsResolveResult,
    AppsScreenshotParams,
    AppsScreenshotResult,
    AppsScrollParams,
    AppsSetValueParams,
    AppsStateParams,
    AppsStateResult,
    AppsTypeParams,
    AppsWaitParams,
    AppsWaitResult,
)
from atlas.api.contracts.mac_coding_jobs import (
    CodingCheckParams,
    CodingCheckResult,
    CodingDiffParams,
    CodingDiffResult,
    CodingDumpParams,
    CodingDumpResult,
    CodingJobOnTheMac,
    CodingOpenFolderParams,
    CodingOpenFolderResult,
    CodingPullRequestParams,
    CodingPullRequestResult,
    CodingRemoveParams,
    CodingRemoveResult,
    CodingReplyParams,
    CodingStartParams,
    CodingStatusParams,
    CodingStopParams,
    CodingTranscriptParams,
    CodingTranscriptResult,
)
from atlas.api.contracts.mac_commands import (
    CommandsCheckParams,
    CommandsJobResult,
    CommandsRunParams,
    CommandsRunResult,
    CommandsShellParams,
    CommandsShellResult,
    CommandsStopParams,
)
from atlas.api.contracts.mac_contacts import ContactsFindParams, ContactsFindResult
from atlas.api.contracts.mac_files import (
    FilesChangeParams,
    FilesChangeResult,
    FilesListParams,
    FilesListResult,
    FilesOpenParams,
    FilesOpenResult,
    FilesPatchParams,
    FilesPatchResult,
    FilesReadParams,
    FilesReadResult,
    FilesSearchParams,
    FilesSearchResult,
    FilesWriteParams,
    FilesWriteResult,
)
from atlas.api.contracts.obsidian import (
    ObsidianReadParams,
    ObsidianReadResult,
    ObsidianSearchParams,
    ObsidianSearchResult,
    ObsidianWriteParams,
    ObsidianWriteResult,
)
from atlas.api.contracts.project_folders import CodingProjectsParams, CodingProjectsResult
from atlas.api.contracts.screen_control import (
    DeviceScreenAborted,
    ScreenDeviceParams,
    ScreenDeviceResult,
)

# A connector Atlas reaches only on the user's computer, once the user switches it on there.
# mac_files is the user's files: anywhere on the Mac for chat, the Wiki folders for the LLM wiki;
# mac_commands is read-only commands run in a sealed box on the Mac, for chat; mac_apps is apps on
# the computer driven through the Helper, for a chat's userComputerUse Subagent; mac_contacts is
# the Mac's own Contacts; apple_mail is Mail.app's accounts, read and drafted in; mac_glances is
# the Mac sending Glances (`desktop.glances`), off until the user turns it on.
type DeviceConnector = Literal[
    "apple_notes",
    "imessage",
    "mac_files",
    "mac_commands",
    "mac_apps",
    "mac_screen_control",
    "mac_contacts",
    "apple_mail",
    "obsidian",
    "mac_glances",
]
type DevicePlatform = Literal["macos", "windows", "linux"]
# One of the folders Files reads on a Mac: Desktop, Documents, Downloads and iCloud Drive.
type FilesFolder = Literal["desktop", "documents", "downloads", "icloud_drive"]


class DeviceHello(BaseModel):
    """The line's first frame: which Device this is, and what is switched on there."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["hello"]
    device_id: str
    name: str = Field(
        description="The computer's name as the user knows it, such as \"Rowan's MacBook Pro\"."
    )
    platform: DevicePlatform
    connectors: list[DeviceConnector]
    timezone: str | None = Field(
        default=None,
        description=(
            'The zone the computer\'s clock is in, an IANA name such as "Asia/Kolkata" (an '
            "older name is taken as its current one). An older Atlas leaves it out."
        ),
    )
    mac_route: bool = Field(
        default=False,
        description=(
            "Whether the cloud computer's browsing goes through this Mac: the user's "
            "switch, on even while this Mac's traffic line is closed. An older Atlas "
            "leaves it out."
        ),
    )
    files_open: list[FilesFolder] | None = Field(
        default=None,
        description=(
            "With Files on, the folders left in for it that macOS lets Atlas open now: "
            "none until the user's own press asks macOS for one, or with Full Disk "
            "Access. An older Atlas, and one with Files off, leaves it out (None: not "
            "known)."
        ),
    )


class DeviceConnectors(BaseModel):
    """What is switched on here now, said again each time it changes, as the hello says it.

    It changes when the user switches a connector or a folder of Files, and when macOS lets Atlas
    into a folder or keeps it out."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["connectors"]
    connectors: list[DeviceConnector]
    files_open: list[FilesFolder] | None = None


class DeviceTimezone(BaseModel):
    """The computer's clock moved to another zone while the line is open; answered by ready."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["timezone"]
    timezone: str


class DeviceMacRoute(BaseModel):
    """The user switched the Mac route on or off here while the line is open; answered by ready."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["mac_route"]
    on: bool


class DeviceCodingJobEnded(BaseModel):
    """A coding job on this Mac ended a turn: how it stands now. Sent again after each hello until
    the engine answers it with `coding_job_heard`
    (docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md)."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["coding_job_ended"]
    job: CodingJobOnTheMac


class DeviceActive(BaseModel):
    """The user is using this Device now; Atlas asks the one used last first."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["active"]


class NotesSearchParams(BaseModel):
    """Notes whose title or words hold every one of the query's words, newest first."""

    model_config = ConfigDict(extra="forbid")

    query: str
    limit: int


class NoteFound(BaseModel):
    """A note as a search finds it, with words around where it matched."""

    model_config = ConfigDict(extra="forbid")

    id: str
    title: str
    folder: str
    account: str = Field(description="The Notes account it is in, such as iCloud or On My Mac.")
    modified: str = Field(description="When it last changed, ISO 8601 with the Mac's offset.")
    snippet: str
    shared: bool | None = Field(
        description="Whether other people can see it; null when Notes won't say."
    )
    locked: bool


class NotesSearchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    notes: list[NoteFound]
    more: bool = Field(description="More notes matched than the limit.")


class NotesReadParams(BaseModel):
    """One note by its id from a search."""

    model_config = ConfigDict(extra="forbid")

    id: str


class NoteText(BaseModel):
    """A whole note's plain words (a locked note is refused instead)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    title: str
    folder: str
    account: str
    modified: str
    shared: bool | None
    text: str


class NotesReadResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: NoteText


class NoteRef(BaseModel):
    """A note Atlas made or added to: where it is, and whether others can see it."""

    model_config = ConfigDict(extra="forbid")

    id: str
    title: str
    folder: str
    account: str
    shared: bool | None = Field(description="Null when Notes won't say, which counts as shared.")


class NotesCreateParams(BaseModel):
    """A new note made of plain words, in `folder` (by name) or Notes' default folder."""

    model_config = ConfigDict(extra="forbid")

    title: str
    text: str
    folder: str | None


class NotesCreateResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    created: NoteRef


class NotesAppendParams(BaseModel):
    """Plain words added to the end of a note. With `private_only`, a note others can (or may)
    see is left as it is and the answer says so."""

    model_config = ConfigDict(extra="forbid")

    id: str
    text: str
    private_only: bool


class NotesAppendResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: NoteRef
    appended: bool = Field(
        description="False when `private_only` kept the words off a note others can (or may) see."
    )


class FilesScopeParams(BaseModel):
    """Check whether an exact path belongs to the current background file reach."""

    model_config = ConfigDict(extra="forbid")

    path: str
    folder: bool = False


class FilesScopeResult(BaseModel):
    """`path`: the asked path as files.changed names it, links followed and `.` and case settled.
    `read_path`: the same file or folder as files.read and files.list name it, where it really is
    (Desktop or Documents kept in iCloud Drive: under `~/Library/Mobile Documents/…`).

    A folder still ends in `/` in both; a path out of reach or absent comes back as asked."""

    model_config = ConfigDict(extra="forbid")

    path: str
    read_path: str
    eligible: bool
    present: bool
    reason: str | None


class FilesChangedParams(BaseModel):
    """Files on the Mac changed or arrived in a window, newest changed first, a page at a time.

    The window is `since` or later and before `before` (Unix seconds; null: no bound on that
    side): a file's contents changed in it, or, at `since` or later, it arrived in its folder
    (copied, moved, downloaded or unzipped there with its contents' old date, which is the date
    it is listed and ordered by). `cursor` is null for the first page, else the last page's.
    Only files that pass
    Filter 1: in a folder switched on here (Desktop, Documents, Downloads, iCloud Drive), one of
    the kinds Atlas reads, not hidden or in a hidden, app or code folder, at most `most_bytes`
    and, when the Mac knows, `most_pages` pages (the profile's `llm_wiki.file_mb` and
    `pages_max`), and downloaded to the Mac.
    """

    model_config = ConfigDict(extra="forbid")

    since: float | None
    before: float | None
    cursor: str | None
    most_bytes: Annotated[int, Field(ge=0)]
    most_pages: Annotated[int, Field(ge=0)]


class MacFile(BaseModel):
    """A file on the user's Mac as it is now."""

    model_config = ConfigDict(extra="forbid")

    path: str = Field(
        description='Where it is, from the user\'s home folder: "~/Desktop/Acme_orgchart.pdf".'
    )
    size: int = Field(description="In bytes.")
    changed: float = Field(description="When its contents last changed, Unix seconds.")
    pages: int | None = Field(
        description="The pages Spotlight counts in it; null when the Mac doesn't know."
    )
    fingerprint: str = Field(description="SHA-256 of its contents, hex.")


class FilesChangedResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    files: list[MacFile]
    cursor: str | None = Field(
        description=(
            "Pass it back for the next page; null when this page was the last. A page may "
            "hold fewer files than others, even none, while more follow."
        )
    )
    incomplete_folders: list[str] = Field(
        default_factory=list,
        description=(
            "Enabled folder prefixes the Mac could not read; absence is never empty coverage."
        ),
    )


class MacFileListed(BaseModel):
    """A file as files.changed listed it."""

    model_config = ConfigDict(extra="forbid")

    path: str
    size: int
    fingerprint: str


class FilesPresentParams(BaseModel):
    """Whether each file is still where it was listed, at most 100 an ask."""

    model_config = ConfigDict(extra="forbid")

    files: Annotated[list[MacFileListed], Field(max_length=100)]


# here: at its path still. moved: not there, but a file of the same size (the same name looked
# at first) with the same fingerprint is, at `moved_to`. gone: neither, or only where Atlas may
# no longer look (a folder switched off, a code folder).
type MacFilePlace = Literal["here", "moved", "gone"]


class MacFilePresence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(description="As asked.")
    place: MacFilePlace
    moved_to: str | None = Field(description="Where it is now, when moved.")


class FilesPresentResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    files: list[MacFilePresence] = Field(
        description=(
            "Classified files, in request order; unknown paths are omitted, never called gone."
        )
    )
    incomplete_folders: list[str] = Field(default_factory=list)
    unknown_paths: list[str] = Field(default_factory=list)


class FilesFetchParams(BaseModel):
    """Up to 1 MiB (1,048,576 bytes) of a listed file's contents from `offset`.

    Refused as `changed` when its contents no longer match `fingerprint`, `not_downloaded` when
    macOS keeps it only in iCloud now, `not_found` when it isn't there, `switched_off` when its
    folder is, and `bad_request` when it isn't a file Filter 1 lets through.
    """

    model_config = ConfigDict(extra="forbid")

    path: str
    fingerprint: str
    offset: Annotated[int, Field(ge=0)]


class FilesFetchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    data: str = Field(description="The bytes, base64.")
    size: int = Field(description="The whole file's size in bytes.")
    end: bool = Field(description="These bytes reach the end of the file.")


type DeviceMethod = Literal[
    "obsidian.search",
    "obsidian.read",
    "obsidian.write",
    "notes.search",
    "notes.read",
    "notes.create",
    "notes.append",
    "imessage.search",
    "imessage.read",
    "imessage.send",
    "imessage.stage",
    "imessage.attachment",
    "imessage.chats",
    "imessage.activity",
    "contacts.find",
    "mail.accounts",
    "mail.search",
    "mail.read",
    "mail.draft",
    "files.scope",
    "files.changed",
    "files.present",
    "files.fetch",
    "files.search",
    "files.list",
    "files.read",
    "files.open",
    "files.change",
    "files.write",
    "files.patch",
    "coding_tools.read",
    "commands.run",
    "commands.shell",
    "commands.check",
    "commands.stop",
    "coding.start",
    "coding.reply",
    "coding.stop",
    "coding.status",
    "coding.dump",
    "coding.transcript",
    "coding.remove",
    "coding.projects",
    "coding.pull_request",
    "coding.artifact",
    "coding.check",
    "coding.diff",
    "coding.open_folder",
    "code.read",
    "code.edit",
    "code.write",
    "code.grep",
    "code.glob",
    "code.shell",
    "code.shell_check",
    "code.shell_stop",
    "code.git_context",
    "apps.list",
    "apps.resolve",
    "apps.permissions",
    "apps.state",
    "apps.screenshot",
    "apps.click",
    "apps.drag",
    "apps.move",
    "apps.scroll",
    "apps.key",
    "apps.type",
    "apps.set_value",
    "apps.action",
    "apps.focus",
    "apps.wait",
    "screen.lease_start",
    "screen.lease_suspend",
    "screen.lease_resume",
    "screen.lease_end",
    "screen.screenshot",
    "screen.click",
    "screen.drag",
    "screen.move",
    "screen.scroll",
    "screen.key",
    "screen.type",
    "screen.hit_test",
    "canvas.render",
]
type DeviceParams = (
    ObsidianSearchParams
    | ObsidianReadParams
    | ObsidianWriteParams
    | NotesSearchParams
    | NotesReadParams
    | NotesCreateParams
    | NotesAppendParams
    | ImessageSearchParams
    | ImessageReadParams
    | ImessageSendParams
    | ImessageStageParams
    | ImessageAttachmentParams
    | ImessageChatsParams
    | ImessageActivityParams
    | ContactsFindParams
    | MailAccountsParams
    | MailSearchParams
    | MailReadParams
    | MailDraftParams
    | FilesScopeParams
    | FilesChangedParams
    | FilesPresentParams
    | FilesFetchParams
    | FilesSearchParams
    | FilesListParams
    | FilesReadParams
    | FilesOpenParams
    | FilesChangeParams
    | FilesWriteParams
    | FilesPatchParams
    | CodingToolsReadParams
    | CommandsRunParams
    | CommandsShellParams
    | CommandsCheckParams
    | CommandsStopParams
    | CodingStartParams
    | CodingReplyParams
    | CodingStopParams
    | CodingStatusParams
    | CodingDumpParams
    | CodingTranscriptParams
    | CodingRemoveParams
    | CodingProjectsParams
    | CodingPullRequestParams
    | CodingCheckParams
    | CodingDiffParams
    | CodingOpenFolderParams
    | CodeReadParams
    | CodeEditParams
    | CodeWriteParams
    | CodeGrepParams
    | CodeGlobParams
    | CodeShellParams
    | CodeShellCheckParams
    | CodeShellStopParams
    | CodeGitContextParams
    | AppsListParams
    | AppsResolveParams
    | AppsPermissionsParams
    | AppsStateParams
    | AppsScreenshotParams
    | AppsClickParams
    | AppsDragParams
    | AppsMoveParams
    | AppsScrollParams
    | AppsKeyParams
    | AppsTypeParams
    | AppsSetValueParams
    | AppsActionParams
    | AppsFocusParams
    | AppsWaitParams
    | ScreenDeviceParams
    | CanvasRenderParams
)
type DeviceResult = (
    ObsidianSearchResult
    | ObsidianReadResult
    | ObsidianWriteResult
    | NotesSearchResult
    | NotesReadResult
    | NotesCreateResult
    | NotesAppendResult
    | ImessageSearchResult
    | ImessageReadResult
    | ImessageSendResult
    | ImessageStageResult
    | ImessageAttachmentResult
    | ImessageChatsResult
    | ImessageActivityResult
    | ContactsFindResult
    | MailAccountsResult
    | MailSearchResult
    | MailReadResult
    | MailDraftResult
    | FilesScopeResult
    | FilesChangedResult
    | FilesPresentResult
    | FilesFetchResult
    | FilesSearchResult
    | FilesListResult
    | FilesReadResult
    | FilesOpenResult
    | FilesChangeResult
    | FilesWriteResult
    | FilesPatchResult
    | CodingToolsReadResult
    | CommandsRunResult
    | CommandsShellResult
    | CommandsJobResult
    | CodingJobOnTheMac
    | CodingDumpResult
    | CodingTranscriptResult
    | CodingRemoveResult
    | CodingProjectsResult
    | CodingPullRequestResult
    | CodingCheckResult
    | CodingDiffResult
    | CodingOpenFolderResult
    | CodeReadResult
    | CodeEditResult
    | CodeWriteResult
    | CodeGrepResult
    | CodeGlobResult
    | CodeShellResult
    | CodeShellStopResult
    | CodeGitContextResult
    | AppsListResult
    | AppsResolveResult
    | AppsPermissionsResult
    | AppsStateResult
    | AppsScreenshotResult
    | AppActed
    | AppsFocusResult
    | AppsWaitResult
    | ScreenDeviceResult
    | CanvasRenderResult
)


class DeviceAnswer(BaseModel):
    """What the Device found or did for the ask with this id; the engine checks `result` against
    that ask's method, and one that doesn't fit fails that ask alone."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["answer"]
    id: str
    result: DeviceResult


# Why a Device didn't do an ask: the app (or a file's folder) isn't switched on there, the
# computer doesn't allow Atlas into it, what was asked for isn't there or is locked, a file
# changed since it was listed or is kept only in iCloud (reading it would download it), the ask
# made no sense or named a method this Device doesn't know, or the app failed (its words say how);
# a path where passwords and sign-ins are kept is off-limits whatever is asked, and a name already
# taken where a file would go exists. Apps names the permission the computer withholds: Atlas may
# not drive apps there (Accessibility) or see their windows (Screen Recording).
type DeviceRefusalCode = Literal[
    "switched_off",
    "no_permission",
    "not_found",
    "locked",
    "changed",
    "not_downloaded",
    "bad_request",
    "off_limits",
    "exists",
    "failed",
    "accessibility_denied",
    "screen_recording_denied",
    "lease_expired",
    "user_aborted",
    "atlas_window_blocked",
    "secure_input",
    "elevated_window",
]


class DeviceRefusal(BaseModel):
    """The Device didn't do the ask with this id; `message` says why in the user's words."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["refusal"]
    id: str
    code: DeviceRefusalCode
    message: str


type DeviceFrame = Annotated[
    DeviceHello
    | DeviceConnectors
    | DeviceTimezone
    | DeviceMacRoute
    | DeviceActive
    | DeviceCodingJobEnded
    | DeviceScreenAborted
    | DeviceAnswer
    | DeviceRefusal,
    Field(discriminator="type"),
]


class DeviceReady(BaseModel):
    """The engine took the hello, the switches or the zone, and asks this Device by them now."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["ready"] = "ready"


class DeviceAsk(BaseModel):
    """Read or do something on the Device; answered by an answer or a refusal with the same id."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["ask"] = "ask"
    id: str
    method: DeviceMethod
    params: DeviceParams


class DeviceCancel(BaseModel):
    """The engine stopped waiting on the ask `id`: cancel any work still running for it."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["cancel"] = "cancel"
    id: str


class DeviceCodingJobHeard(BaseModel):
    """The engine kept how the coding job `job_id` ended: the Mac stops telling it."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["coding_job_heard"] = "coding_job_heard"
    job_id: str


type DeviceEngineFrame = DeviceReady | DeviceAsk | DeviceCancel | DeviceCodingJobHeard
