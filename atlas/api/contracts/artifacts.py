"""Published cloud results, independently retained from sessions and machine activity."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.account import AccountProvider
from atlas.api.contracts.request_keys import Keyed
from atlas.work_areas import WorkArea


def _none(value: object) -> bool:
    return value is None


type ArtifactKind = Literal[
    "pdf", "office", "text", "markdown", "image", "video", "canvas", "doc", "other"
]
# How a read of a published file with a Drive file went: the Drive file as it is now, or the
# version Atlas made because the drive couldn't be read (`stale`) or the user removed the file from
# it (`removed`). None on a file with no Drive file.
type DriveState = Literal["current", "stale", "removed"]
# Why a spreadsheet, document or deck isn't in the user's Atlas folder: its placement failed (no
# drive_file then, and the file keeps Save to Drive), the folder was shared, so it went to the top
# of the drive, or Atlas last found its Drive file removed from the drive (`removed`: the card says
# so instead of opening it).
type ArtifactDriveProblem = Literal[
    "needs_reconnect", "not_connected", "too_big", "refused", "folder_shared", "removed"
]


type VerificationResult = Literal["passed", "failed", "unavailable", "not_applicable"]


class ArtifactVerification(BaseModel):
    model_config = ConfigDict(extra="forbid")
    structure: VerificationResult
    content: VerificationResult
    layout: VerificationResult
    calculation: VerificationResult
    pages: int
    warnings: list[str]


class DriveFileView(BaseModel):
    """A published file's Drive file, the user's own file in their Atlas folder.

    `account` is the connection's account it is in, `app` what it opens in (Google Sheets), and
    `link` its web link, which opens only in the user's browser.
    """

    model_config = ConfigDict(extra="forbid")
    provider: AccountProvider
    account: str
    app: str
    link: str


class ArtifactView(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)
    id: str
    task_id: str
    session_id: str
    root_session_id: str | None = Field(
        default=None,
        exclude_if=_none,
        description=(
            "Only for a Subagent's file: the session of the chat (or other work) that started "
            "its Subagents (`published_files.root_sessions`). Make keeps a file's saves together "
            "by it. A file without it is its own session's; left out so a card's files cost no "
            "more to send."
        ),
    )
    area: WorkArea | None = Field(
        default=None,
        exclude_if=_none,
        description="The work area of the chat (or other work) it was made in; null for none.",
    )
    reply_id: int | None
    name: str
    kind: ArtifactKind
    media_type: str
    size: int
    digest: str
    created_at: float
    verification: ArtifactVerification | None = Field(default=None, exclude_if=_none)
    source_path: str | None = Field(
        default=None,
        description=(
            "Where on the cloud computer it was published from, which a chat's MEDIA: line names."
        ),
    )
    drive_file: DriveFileView | None = None
    drive_problem: ArtifactDriveProblem | None = None
    storyboard: bool = Field(
        default=False,
        description=(
            "A deck's storyboard: its plan for the user to approve, never the deck. Its "
            "card in the chat says so; Documents and What Atlas did never list it "
            "(`published_files.delivered`)."
        ),
    )
    version_of: str | None = Field(
        default=None,
        description=(
            "The Doc or Canvas this file is one version of: each save of a Doc and each "
            "version of a Canvas is a file of its own, and Make's gallery shows the ones "
            "that share this once."
        ),
    )


class ArtifactListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str | None = None
    reply_id: int | None = None


class ArtifactListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    files: list[ArtifactView]
    used_bytes: int
    limit_bytes: int
    warning: bool
    home_projects: list[str] = Field(
        default=[],
        description=(
            "The folders old Projects moved to at the cloud computer's home folder's top, "
            "exactly as it named them (`Acme`, `Downloads (1)`): a `~/` path into one is "
            "the cloud computer's, not the Mac's (`home_paths.in_home_folder`)."
        ),
    )


class ArtifactParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=100)


class ArtifactChangeParams(Keyed, ArtifactParams):
    """ArtifactParams for a method that changes something: with its request key."""


class ArtifactGetResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file: ArtifactView | None


class ArtifactReadParams(ArtifactParams):
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=1_048_576, ge=1, le=1_048_576)


class ArtifactReadResult(BaseModel):
    """A chunk of the file to download: of a Drive file, the Office file it is now.

    `size` and `digest` are of the whole content read, the same for each chunk of one read.
    `name` is what a download saves it as: a Google file's export's name (`territory.xls` comes as
    `territory.xlsx`), else the published file's; None on a preview's chunk.
    """

    model_config = ConfigDict(extra="forbid")
    data: str
    next_offset: int
    eof: bool
    digest: str
    size: int
    drive_state: DriveState | None = None
    name: str | None = None


class ArtifactDeleteResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    deleted: bool


class ArtifactPublishParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    task_id: str
    path: str = Field(min_length=1, max_length=1024)
    expected_digest: str | None = None


class ArtifactTextResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: str
    truncated: bool


class ArtifactPreviewResult(ArtifactReadResult):
    """A chunk of the PDF a preview draws: of a Drive file, its pages as it is now."""


class SheetView(BaseModel):
    """One sheet of a spreadsheet as its cells show, cut to the preview grid's size.

    Each value is text; `truncated` when the sheet held more rows or columns than the grid shows.
    """

    model_config = ConfigDict(extra="forbid")
    name: str
    rows: list[list[str]]
    truncated: bool


class ArtifactSheetsResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sheets: list[SheetView]
    drive_state: DriveState | None = None


class DrivePlaceView(BaseModel):
    """Where a saved file is in the user's drive: whose, and its link."""

    model_config = ConfigDict(extra="forbid")
    provider: AccountProvider
    url: str


type DriveSaveRefusal = Literal["no_drive", "file_missing", "place_failed"]


class ArtifactDriveResult(BaseModel):
    """A published file saved to the user's Drive or OneDrive: where it is, or why it isn't."""

    model_config = ConfigDict(extra="forbid")
    place: DrivePlaceView | None = None
    refused: DriveSaveRefusal | None = None
