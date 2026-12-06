"""What chat asks of Files on the rep's Mac over the device line, anywhere on the Mac the rep
asks (docs/adr/2026-10-12-files-reach-the-whole-mac-at-the-reps-request.md); the LLM wiki's own
asks, kept to the Wiki folders, are files.changed, files.present and files.fetch in device.py.

A path is `~/…` from the rep's home folder, or absolute (`/Volumes/T7/…`). The Mac follows it to
where it really is before anything else: where passwords and sign-ins are kept is off-limits
however it is reached, left out of searches and lists and refused as `off_limits` when named."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

# What a file is, as Spotlight's content types group them; `other` is anything else.
type MacFileKind = Literal[
    "folder", "pdf", "document", "spreadsheet", "presentation", "image", "text", "other"
]


class FilesSearchParams(BaseModel):
    """Files on the Mac holding `words` (Spotlight's index of their contents and names) and/or
    with `name` in their name, newest changed first. Every bound given narrows: one `kind`, under
    `folder` (default: the home folder and every mounted volume), changed at or after
    `changed_after` and before `changed_before` (Unix seconds). Where Spotlight is off or finds
    nothing under `folder`, a bounded walk over names there fills in."""

    model_config = ConfigDict(extra="forbid")

    words: str | None
    name: str | None
    kind: MacFileKind | None
    folder: str | None
    changed_after: float | None
    changed_before: float | None
    limit: Annotated[int, Field(ge=1, le=50)]


class FoundMacFile(BaseModel):
    """A file or folder on the Mac as it is now."""

    model_config = ConfigDict(extra="forbid")

    path: str
    # In bytes; 0 for a folder.
    size: int
    # When its contents last changed, Unix seconds.
    changed: float
    kind: MacFileKind
    # macOS keeps it only in iCloud now: reading it downloads it first.
    only_in_icloud: bool


class FilesSearchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    files: list[FoundMacFile]
    # More matched than `limit`.
    more: bool
    # Spotlight couldn't search somewhere asked (off, it found nothing, or a drive it doesn't
    # index), so files from there came from a walk over names, which never looks inside files.
    walked: bool


class FilesListParams(BaseModel):
    """One folder's entries, folders first then by name; hidden ones only with `hidden`."""

    model_config = ConfigDict(extra="forbid")

    path: str
    hidden: bool
    limit: Annotated[int, Field(ge=1, le=200)]


class MacFolderEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    folder: bool
    # In bytes; 0 for a folder.
    size: int
    # Unix seconds.
    changed: float


class FilesListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The folder, spelled from the home folder where it is under it.
    path: str
    entries: list[MacFolderEntry]
    # How many entries were left out past `limit`.
    more: Annotated[int, Field(ge=0)]


class FilesReadParams(BaseModel):
    """Up to 1 MiB (1,048,576 bytes) of a file's contents from `offset`. The first ask
    (`fingerprint` null) learns the file's fingerprint; every later one passes it back and is
    refused as `changed` once the file no longer matches. A file macOS keeps only in iCloud is
    downloaded first, and refused as `not_downloaded` when that takes over a minute."""

    model_config = ConfigDict(extra="forbid")

    path: str
    fingerprint: str | None
    offset: Annotated[int, Field(ge=0)]


class FilesReadResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Where the file really is, as the rep sees it.
    path: str
    # The bytes, base64.
    data: str
    # The whole file's size in bytes.
    size: int
    # These bytes reach the end of the file.
    end: bool
    # SHA-256 of the whole file's contents, hex.
    fingerprint: str
    # When its contents last changed, Unix seconds.
    changed: float


type OpenWith = Literal["app", "finder"]


class FilesOpenParams(BaseModel):
    """Open a file or folder on the rep's screen: in its own app (`app`), or shown selected in a
    Finder window (`finder`)."""

    model_config = ConfigDict(extra="forbid")

    path: str
    how: OpenWith


class FilesOpenResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Where it really is, as the rep sees it.
    path: str


# rename: `path` to `name` in its folder. move, copy: `path` into the folder `to`, as `name` when
# given. trash: `path` to the Trash. make_folder: a folder `name` in the folder `path`.
type MacFileChange = Literal["rename", "move", "copy", "trash", "make_folder"]


class FilesChangeParams(BaseModel):
    """Change one file or folder on the rep's Mac. A name already taken where it would go is
    refused as `exists`, unless `replace`, and then what is there goes to the Trash first.
    Refused as `off_limits` where passwords and sign-ins are kept, and `bad_request` inside a
    connected Obsidian vault (Obsidian's own tools change it), for the home folder, its own
    folders (Desktop, Documents, …) and a drive itself, and for a folder that can't be checked for
    such a place: over 100,000 files and folders, or it or a folder in it can't be looked inside."""

    model_config = ConfigDict(extra="forbid")

    action: MacFileChange
    path: str
    to: str | None
    name: str | None
    replace: bool


class FilesChangeResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Where it is now, as the rep sees it; for trash, where it was.
    path: str
    # What went to the Trash, as the rep saw it: the file trashed, or one replaced.
    trashed: list[str]


class FilesWriteParams(BaseModel):
    """Up to 1 MiB (1,048,576 bytes) of a new file at `path`, from `offset`, all of one `upload`
    in order. The bytes wait beside it under a hidden name until the chunk that `end`s them, when
    the file takes its place: a name already taken gets " 2" (" 3", …) before its extension,
    unless `replace`, and then what is there goes to the Trash first. Refused as `off_limits`
    where passwords and sign-ins are kept, and `bad_request` inside a connected Obsidian vault or
    for a chunk out of order."""

    model_config = ConfigDict(extra="forbid")

    path: str
    # The same for every chunk of one file: hex, never a path.
    upload: Annotated[str, Field(pattern=r"^[0-9a-f]{8,64}$")]
    offset: Annotated[int, Field(ge=0)]
    # The bytes, base64.
    data: str
    end: bool
    replace: bool


class FilesWriteResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Where the file is (or, before its last chunk, will be asked to go), as the rep sees it.
    path: str
    # What a replaced file went to the Trash as, as the rep saw it.
    trashed: list[str]
