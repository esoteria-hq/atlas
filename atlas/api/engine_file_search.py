"""files.search and files.list for chat, answered by the engine's own Device."""

import os
import re
import unicodedata
from collections import deque
from dataclasses import dataclass
from typing import TYPE_CHECKING

from atlas.api.contracts.mac_files import (
    FilesListParams,
    FilesListResult,
    FilesSearchParams,
    FilesSearchResult,
    FoundMacFile,
    MacFileKind,
    MacFolderEntry,
)
from atlas.api.engine_file_reach import Reach, a_link, and_, resolve
from atlas.devices import local_folders
from atlas.devices.devices import Refused
from atlas.integrations import file_text

if TYPE_CHECKING:
    from atlas.api.engine_files import EngineFiles

# Entries a walk over names looks at, at most, and paths it keeps (anywhere.ts's MOST_WALKED and
# MOST_LOOKED).
MOST_WALKED = 20_000
MOST_LOOKED = 5_000
# Files whose words are looked for inside, at most, for one search, the newest first; of them,
# documents converted to text (a PDF, an Office file), each about half a second.
MOST_READ_INSIDE = 2_000
MOST_CONVERTED = 20
# A file larger than this isn't looked inside; of a text file, only this much is.
MOST_BYTES_INSIDE = 20 * 1024 * 1024
TEXT_READ = 2 * 1024 * 1024
# Files' words kept, the latest used, by where each is and how it was then.
REMEMBERED = 500

# What a file is, by its ending (src/shared/mac-file-kinds.ts).
KINDS: dict[str, MacFileKind] = {
    **dict.fromkeys((".pdf",), "pdf"),
    **dict.fromkeys((".doc", ".docx", ".pages", ".rtf", ".odt"), "document"),
    **dict.fromkeys((".xls", ".xlsx", ".numbers", ".csv", ".tsv", ".ods"), "spreadsheet"),
    **dict.fromkeys((".ppt", ".pptx", ".key", ".odp"), "presentation"),
    **dict.fromkeys(
        (".png", ".jpg", ".jpeg", ".gif", ".heic", ".tif", ".tiff", ".webp", ".svg"), "image"
    ),
    **dict.fromkeys(
        (".txt", ".md", ".markdown", ".json", ".yaml", ".yml", ".html", ".htm", ".xml"), "text"
    ),
}
# Folders shown as one file (a Keynote deck saved as a package).
PACKAGES = frozenset({".key", ".pages", ".numbers"})


def kind_of(name: str, folder: bool) -> MacFileKind:
    extension = os.path.splitext(name)[1].lower()
    if folder and extension not in PACKAGES:
        return "folder"
    return KINDS.get(extension, "other")


def folded(text: str) -> str:
    """`text` in lower case without its accents."""
    return "".join(
        c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c)
    ).lower()


def words_of(said: str | None) -> list[str]:
    """The words in `said`, folded, punctuation dropped (words.ts)."""
    return [word for word in re.split(r"[\W_]+", folded(said or "")) if word]


@dataclass(frozen=True)
class _Entry:
    real: str
    shown: str
    kind: MacFileKind
    stats: os.stat_result

    @property
    def changed(self) -> float:
        return self.stats.st_mtime


class Insides:
    """The words inside files a search read, folded, kept by where each file is and how it was
    then (inode, size, times), so a search asked again reads only what changed."""

    def __init__(self) -> None:
        self._known: dict[str, tuple[tuple[int, int, int, int], str]] = {}

    def known(self, entry: _Entry) -> str | None:
        kept = self._known.get(entry.real)
        return kept[1] if kept is not None and kept[0] == _signature(entry.stats) else None

    def keep(self, entry: _Entry, words: str) -> None:
        self._known.pop(entry.real, None)
        self._known[entry.real] = (_signature(entry.stats), words)
        if len(self._known) > REMEMBERED:
            self._known.pop(next(iter(self._known)))


def _signature(stats: os.stat_result) -> tuple[int, int, int, int]:
    return (stats.st_ino, stats.st_size, stats.st_mtime_ns, stats.st_ctime_ns)


def _search_scopes(
    files: "EngineFiles", reach: Reach, params: FilesSearchParams, *, whole_disk: bool
) -> list[str]:
    if params.folder is None or params.folder.rstrip("/") == "~":
        if not whole_disk:
            return [root.real for root in reach.on_roots()]
        home_prefix = reach.home.rstrip(os.sep) + os.sep
        return [
            reach.home,
            *(
                root.real
                for root in reach.roots
                if root.folder.key == local_folders.MOUNTED
                and root.real != reach.home
                and not root.real.startswith(home_prefix)
            ),
        ]
    scope = resolve(reach, params.folder, files.name, whole_disk=whole_disk)
    if not os.path.isdir(scope):
        raise Refused("bad_request", f"{params.folder} isn't a folder.")
    return [scope]


def search(files: "EngineFiles", params: FilesSearchParams) -> FilesSearchResult:
    reach = files.reach()
    whole_disk = files.whole_disk_chat(requested=params.whole_disk)
    scopes = _search_scopes(files, reach, params, whole_disk=whole_disk)
    named = words_of(params.name)
    said = words_of(params.words)
    walked, walk_cut = _walk(reach, scopes, whole_disk=whole_disk)
    entries = [entry for entry in walked if _fits(entry, params, named)]
    entries.sort(key=lambda entry: (-entry.changed, entry.shown))
    matched: list[_Entry] = []
    inside_left = False
    read = converted = 0
    for entry in entries:
        if len(matched) > params.limit:
            break
        name = folded(os.path.basename(entry.real))
        if all(word in name for word in said):
            matched.append(entry)
            continue
        words = files.insides.known(entry)
        if words is None and _looked_inside(entry):
            converts = file_text.is_document(_reader_kind(entry) or "")
            if read >= MOST_READ_INSIDE or (converts and converted >= MOST_CONVERTED):
                inside_left = True
                continue
            read += 1
            converted += converts
            words = _words_inside(entry)
            files.insides.keep(entry, words)
        if words is not None and all(word in words for word in said):
            matched.append(entry)
    page = matched[: params.limit]
    return FilesSearchResult(
        files=[
            FoundMacFile(
                path=entry.shown,
                size=0 if entry.kind == "folder" else entry.stats.st_size,
                changed=entry.changed,
                kind=entry.kind,
                only_in_icloud=False,
            )
            for entry in page
        ],
        more=len(matched) > len(page) or walk_cut,
        walked=inside_left,
    )


def _fits(entry: _Entry, params: FilesSearchParams, named: list[str]) -> bool:
    name = folded(os.path.basename(entry.real))
    return (
        (params.kind is None or entry.kind == params.kind)
        and all(word in name for word in named)
        and (params.changed_after is None or entry.changed >= params.changed_after)
        and (params.changed_before is None or entry.changed < params.changed_before)
    )


def _walk(
    reach: Reach, scopes: list[str], *, whole_disk: bool = False
) -> tuple[list[_Entry], bool]:
    found: list[_Entry] = []
    queue = deque(scopes)
    looked = 0
    seen: set[str] = set()
    while queue:
        folder = queue.popleft()
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            continue
        for name in names:
            looked += 1
            if looked > MOST_WALKED or len(found) >= MOST_LOOKED:
                return found, True
            at = os.path.join(folder, name)
            if name.startswith("."):
                continue
            entry = _entry(reach, at, whole_disk=whole_disk)
            if entry is None or entry.real in seen:
                continue
            seen.add(entry.real)
            found.append(entry)
            if entry.kind == "folder" and not a_link(at) and not name.endswith(".app"):
                queue.append(at)
    return found, False


def _entry(reach: Reach, at: str, *, whole_disk: bool = False) -> _Entry | None:
    try:
        real = os.path.realpath(at)
        stats = os.stat(real)
    except OSError:
        return None
    if reach.off_limits(at) or reach.off_limits(real):
        return None
    if not whole_disk:
        root = reach.root_of(real)
        if root is None or root.folder.key not in reach.on:
            return None
    folder = os.path.isdir(real)
    return _Entry(real, reach.shown(real), kind_of(os.path.basename(real), folder), stats)


def _reader_kind(entry: _Entry) -> str | None:
    return file_text.readable("application/octet-stream", os.path.basename(entry.real))


def _looked_inside(entry: _Entry) -> bool:
    return (
        entry.kind != "folder"
        and entry.stats.st_size <= MOST_BYTES_INSIDE
        and _reader_kind(entry) is not None
    )


def _words_inside(entry: _Entry) -> str:
    kind = _reader_kind(entry) or ""
    try:
        with open(entry.real, "rb") as file:
            content = file.read() if file_text.is_document(kind) else file.read(TEXT_READ)
    except OSError:
        return ""
    if not file_text.is_document(kind):
        return folded(content.decode("utf-8", errors="ignore"))
    extracted = file_text.extract(content, kind)
    return folded(extracted.text) if extracted.status != "failed" else ""


def list_folder(files: "EngineFiles", params: FilesListParams) -> FilesListResult:
    reach = files.reach()
    whole_disk = files.whole_disk_chat(requested=params.whole_disk)
    if not whole_disk and params.path.rstrip("/") == "~":
        folders = [root.shown for root in reach.on_roots()]
        raise Refused(
            "bad_request",
            f"Atlas reads only some folders on {files.name}: list one of them, "
            f"{and_(folders) if folders else 'none switched on'}.",
        )
    real = resolve(reach, params.path, files.name, whole_disk=whole_disk)
    if not os.path.isdir(real):
        raise Refused("bad_request", f"{params.path} isn't a folder.")
    try:
        names = os.listdir(real)
    except OSError as error:
        raise Refused("failed", f"Atlas couldn't open {params.path}: {error.strerror}.") from None
    entries = [
        entry
        for name in names
        if params.hidden or not name.startswith(".")
        if (entry := _entry(reach, os.path.join(real, name), whole_disk=whole_disk)) is not None
    ]
    entries.sort(key=lambda e: (e.kind != "folder", os.path.basename(e.shown).casefold()))
    return FilesListResult(
        path=reach.shown(real),
        entries=[
            MacFolderEntry(
                name=os.path.basename(entry.shown),
                folder=entry.kind == "folder",
                size=0 if entry.kind == "folder" else entry.stats.st_size,
                changed=entry.changed,
            )
            for entry in entries[: params.limit]
        ],
        more=max(0, len(entries) - params.limit),
    )
