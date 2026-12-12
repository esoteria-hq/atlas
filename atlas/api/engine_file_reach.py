"""What the engine's own Device may reach of the computer it runs on."""

import hashlib
import os
from dataclasses import dataclass, field
from typing import Literal

from atlas.devices.devices import Refused
from atlas.devices.local_folders import Folder, OffLimits

# The kinds Filter 1 lets through (filter.ts's KINDS_READ).
KINDS_READ = frozenset({".pdf", ".docx", ".pptx", ".xlsx", ".xls", ".csv", ".txt", ".md"})
# A folder by one of these names is skipped whole, as is one holding .git or ending in .app.
CODE_FOLDERS = frozenset(
    {"node_modules", ".venv", "venv", "__pycache__", "dist", "build", "target"}
)
# A files.read answer carries at most this many bytes.
CHUNK_BYTES = 1024 * 1024
# Fingerprints kept, the latest used.
REMEMBERED = 1_000


@dataclass(frozen=True)
class Root:
    """One folder Files reads, where it really is, and how it is shown: `~/Documents`."""

    folder: Folder
    real: str
    shown: str


type Place = (
    tuple[Literal["in_reach"], Folder, str]
    | tuple[Literal["switched_off"], Folder, str]
    | tuple[Literal["out_of_reach"], None, str]
)


@dataclass
class Reach:
    """The folders as they are at one ask: which are on, where each really is, and which folders
    in them Filter 1 skips (worked out once a folder)."""

    home: str
    roots: list[Root]
    on: frozenset[str]
    off_limits: OffLimits
    _skips: dict[str, bool] = field(default_factory=dict[str, bool])

    def shown(self, real: str) -> str:
        """`real` as the user sees it: from `~` under the home folder, else where it is."""
        return from_home(real, self.home)

    def named(self, path: str) -> str:
        """Where a path the engine names (`~/…` or absolute) points, before links are followed."""
        if path == "~":
            return self.home
        if path.startswith(("~/", "~" + os.sep)):
            return os.path.normpath(os.path.join(self.home, path[2:]))
        if os.path.isabs(path):
            return os.path.normpath(path)
        raise Refused("bad_request", "Give a path from ~ (the home folder) or from /.")

    def root_of(self, real: str) -> Root | None:
        """The folder `real` is in, the deepest first; None outside them all."""
        folded = self.off_limits.fold(real)
        within: list[Root] = []
        for r in self.roots:
            root_folded = self.off_limits.fold(r.real)
            prefix = root_folded if root_folded.endswith(os.sep) else root_folded + os.sep
            if folded == root_folded or folded.startswith(prefix):
                within.append(r)
        return max(within, key=lambda root: len(root.real), default=None)

    def place(self, real: str) -> Place:
        """Where the file at `real` (its real path) is for Filter 1."""
        root = self.root_of(real)
        if root is None or real == root.real or self.off_limits(real):
            return ("out_of_reach", None, real)
        below = os.path.relpath(real, root.real).split(os.sep)
        if root.folder.key not in self.on:
            return ("switched_off", root.folder, real)
        if below[-1].startswith("."):
            return ("out_of_reach", None, real)
        folder = root.real
        for name in below[:-1]:
            folder = os.path.join(folder, name)
            if self.skipped(folder):
                return ("out_of_reach", None, real)
        return ("in_reach", root.folder, f"{root.shown}/{'/'.join(below)}")

    def skipped(self, folder: str) -> bool:
        """Whether Filter 1 skips the folder whole: hidden, an app, a code folder."""
        if folder not in self._skips:
            name = os.path.basename(folder)
            self._skips[folder] = (
                name.startswith(".")
                or name.lower().endswith(".app")
                or name in CODE_FOLDERS
                or os.path.lexists(os.path.join(folder, ".git"))
            )
        return self._skips[folder]

    def on_roots(self) -> list[Root]:
        return [root for root in self.roots if root.folder.key in self.on]

    def folder_names(self) -> str:
        names = [root.folder.name for root in self.on_roots()]
        return and_(names) if names else "none"


def readable(name: str) -> bool:
    """A file Filter 1 lets through, by its name: one of the kinds Atlas reads, not hidden, not
    Office's own lock file (`~$Deck.pptx`)."""
    return (
        os.path.splitext(name)[1].lower() in KINDS_READ
        and not name.startswith(".")
        and not name.startswith("~$")
    )


class Fingerprints:
    """Each file's SHA-256, worked out again only when the file changed since (by its inode, size
    and times), so a file sent a chunk at a time is read through once."""

    def __init__(self) -> None:
        self._known: dict[str, tuple[tuple[int, int, int, int], str]] = {}

    def of(self, real: str, stats: os.stat_result) -> str:
        signature = (stats.st_ino, stats.st_size, stats.st_mtime_ns, stats.st_ctime_ns)
        known = self._known.pop(real, None)
        if known is None or known[0] != signature:
            digest = hashlib.sha256()
            with open(real, "rb") as file:
                for chunk in iter(lambda: file.read(CHUNK_BYTES), b""):
                    digest.update(chunk)
            known = (signature, digest.hexdigest())
        self._known[real] = known
        if len(self._known) > REMEMBERED:
            self._known.pop(next(iter(self._known)))
        return known[1]


def resolve(reach: Reach, path: str, computer: str, *, whole_disk: bool = False) -> str:
    """Where `path` really is, links followed, when chat may reach it: in a folder switched on (or
    anywhere not off-limits when `whole_disk` is on), and not where keys and sign-ins are kept.
    Raises Refused otherwise."""
    named = reach.named(path)
    if reach.off_limits(named):
        raise off_limits(computer)
    try:
        real = os.path.realpath(named, strict=True)
    except OSError:
        raise Refused("not_found", f"{path} isn't on {computer}.") from None
    if reach.off_limits(real):
        raise off_limits(computer)
    if whole_disk:
        return real
    root = reach.root_of(real)
    if root is None:
        raise Refused(
            "bad_request",
            f"{path} isn't in the folders Atlas reads on {computer}: {reach.folder_names()}."
            " Ask the user to move it into one of them.",
        )
    if root.folder.key not in reach.on:
        raise Refused(
            "switched_off",
            f"{root.folder.name} is switched off for Atlas on {computer} (config.yaml's files:).",
        )
    return real


def off_limits(computer: str) -> Refused:
    return Refused(
        "off_limits",
        f"That's where {computer} keeps keys, passwords or sign-ins, which Atlas never opens.",
    )


def and_(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def a_link(path: str) -> bool:
    """Whether `path` is a link: a symbolic one, or a junction, Windows's link to a folder, which
    os.walk would walk into."""
    return os.path.islink(path) or os.path.isjunction(path)


def from_home(real: str, home: str) -> str:
    """`real` from `~` when it is under `home`, its folders parted by "/" as a Mac's paths are
    on every computer; else where it is."""
    try:
        under = os.path.relpath(real, home)
    except ValueError:
        return real
    if under == ".":
        return "~"
    return real if under.startswith("..") else "~/" + under.replace(os.sep, "/")
