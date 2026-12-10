"""What chat asks of Files on the user's Mac over the device line, anywhere on the Mac the user
asks (docs/adr/2026-10-12-files-reach-the-whole-mac-at-the-reps-request.md); the LLM wiki's own
asks, kept to the Wiki folders, are files.changed, files.present and files.fetch in device.py."""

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
    whole_disk: bool = Field(
        default=False,
        description=(
            "Search outside the enabled folders when the user enabled whole-disk chat reach."
        ),
    )


class FoundMacFile(BaseModel):
    """A file or folder on the Mac as it is now."""

    model_config = ConfigDict(extra="forbid")

    path: str
    size: int = Field(description="In bytes; 0 for a folder.")
    changed: float = Field(description="When its contents last changed, Unix seconds.")
    kind: MacFileKind
    only_in_icloud: bool = Field(
        description="macOS keeps it only in iCloud now: reading it downloads it first."
    )


class FilesSearchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    files: list[FoundMacFile]
    more: bool = Field(description="More matched than `limit`.")
    walked: bool = Field(
        description=(
            "Spotlight couldn't search somewhere asked (off, it found nothing, or a drive "
            "it doesn't index), so files from there came from a walk over names, which "
            "never looks inside files."
        )
    )


class FilesListParams(BaseModel):
    """One folder's entries, folders first then by name; hidden ones only with `hidden`."""

    model_config = ConfigDict(extra="forbid")

    path: str
    hidden: bool
    limit: Annotated[int, Field(ge=1, le=200)]
    whole_disk: bool = Field(
        default=False,
        description=(
            "List outside the enabled folders when the user enabled whole-disk chat reach."
        ),
    )


class MacFolderEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    folder: bool
    size: int = Field(description="In bytes; 0 for a folder.")
    changed: float = Field(description="Unix seconds.")


class FilesListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(description="The folder, spelled from the home folder where it is under it.")
    entries: list[MacFolderEntry]
    more: Annotated[int, Field(ge=0, description="How many entries were left out past `limit`.")]


class FilesReadParams(BaseModel):
    """Up to 1 MiB (1,048,576 bytes) of a file's contents from `offset`. The first ask
    (`fingerprint` null) learns the file's fingerprint; every later one passes it back and is
    refused as `changed` once the file no longer matches. A file macOS keeps only in iCloud is
    downloaded first, and refused as `not_downloaded` when that takes over a minute."""

    model_config = ConfigDict(extra="forbid")

    path: str
    fingerprint: str | None
    offset: Annotated[int, Field(ge=0)]
    whole_disk: bool = Field(
        default=False,
        description=(
            "Read outside the enabled folders when the user enabled whole-disk chat reach."
        ),
    )


class FilesReadResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(description="Where the file really is, as the user sees it.")
    data: str = Field(description="The bytes, base64.")
    size: int = Field(description="The whole file's size in bytes.")
    end: bool = Field(description="These bytes reach the end of the file.")
    fingerprint: str = Field(description="SHA-256 of the whole file's contents, hex.")
    changed: float = Field(description="When its contents last changed, Unix seconds.")


type OpenWith = Literal["app", "finder"]


class FilesOpenParams(BaseModel):
    """Open a file or folder on the user's screen: in its own app (`app`), or shown selected in a
    Finder window (`finder`)."""

    model_config = ConfigDict(extra="forbid")

    path: str
    how: OpenWith


class FilesOpenResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(description="Where it really is, as the user sees it.")


# rename: `path` to `name` in its folder. move, copy: `path` into the folder `to`, as `name` when
# given. trash: `path` to the Trash. make_folder: a folder `name` in the folder `path`.
type MacFileChange = Literal["rename", "move", "copy", "trash", "make_folder"]


class FilesChangeParams(BaseModel):
    """Change one file or folder on the user's Mac. A name already taken where it would go is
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
    whole_disk: bool = Field(
        default=False,
        description=(
            "Change outside the enabled folders when the user enabled whole-disk chat reach."
        ),
    )


class FilesChangeResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(description="Where it is now, as the user sees it; for trash, where it was.")
    trashed: list[str] = Field(
        description=(
            "What went to the Trash, as the user saw it: the file trashed, or one replaced."
        )
    )


class FilesWriteParams(BaseModel):
    """Up to 1 MiB (1,048,576 bytes) of a new file at `path`, from `offset`, all of one `upload`
    in order. The bytes wait beside it under a hidden name until the chunk that `end`s them, when
    the file takes its place: a name already taken gets " 2" (" 3", …) before its extension,
    unless `replace`, and then what is there goes to the Trash first. Refused as `off_limits`
    where passwords and sign-ins are kept, and `bad_request` inside a connected Obsidian vault or
    for a chunk out of order."""

    model_config = ConfigDict(extra="forbid")

    path: str
    upload: Annotated[
        str,
        Field(
            pattern=r"^[0-9a-f]{8,64}$",
            description="The same for every chunk of one file: hex, never a path.",
        ),
    ]
    offset: Annotated[int, Field(ge=0)]
    data: str = Field(description="The bytes, base64.")
    end: bool
    replace: bool
    whole_disk: bool = Field(
        default=False,
        description=(
            "Write outside the enabled folders when the user enabled whole-disk chat reach."
        ),
    )


class FilesWriteResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(
        description=(
            "Where the file is (or, before its last chunk, will be asked to go), as the "
            "user sees it."
        )
    )
    trashed: list[str] = Field(
        description="What a replaced file went to the Trash as, as the user saw it."
    )


class FilesPatchParams(BaseModel):
    """Replace `old_string` with `new_string` in a plain-text file at `path` on the user's
    computer (`replace_all` replaces every match; otherwise `old_string` must match once). A
    copy of the previous file goes to the Trash first before the updated file takes its place.
    Refused as `changed` when `fingerprint` does not match, `off_limits` where passwords and
    sign-ins are kept, and `bad_request` inside a connected Obsidian vault or when `old_string`
    is not found (or matches more than once without `replace_all`)."""

    model_config = ConfigDict(extra="forbid")

    path: str
    old_string: str
    new_string: str
    replace_all: bool
    fingerprint: str | None = None
    whole_disk: bool = Field(
        default=False,
        description=(
            "Patch outside the enabled folders when the user enabled whole-disk chat reach."
        ),
    )


class FilesPatchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(description="Where the file really is, as the user sees it.")
    replaced: Annotated[int, Field(ge=1, description="How many places were replaced.")]
    diff: str = Field(description="Unified diff of the change.")
    trashed: list[str] = Field(description="Backup copy placed in the Trash, as the user saw it.")
