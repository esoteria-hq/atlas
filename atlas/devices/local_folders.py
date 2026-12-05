"""The folders the engine reads itself on the computer it runs on, where no Mac app answers for the
user's files (a Self-hosted Atlas on Linux, in Docker too, or on Windows), and the places it never
opens there (docs/adr/2026-12-03-the-engine-reads-files-itself-where-no-mac-app-does.md). What
differs by platform is data, `PLATFORMS` by `sys.platform`: its folders under the home folder and
where the system says it keeps them, the places off-limits there, and whether its names ignore
case. A Mac has no entry: there the Atlas app owns the folders macOS grants it. Each folder is on
until config.yaml's `files:` switches it off (`files: false` switches them all off)."""

import json
import os
import re
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from atlas import config_profile, paths
from atlas.config_file import load
from atlas.devices import windows_folders


@dataclass(frozen=True)
class Folder:
    """One folder Files reads: `key` names it on the device line and in config.yaml's `files:`."""

    key: str
    name: str
    path: Path


def _nowhere(_key: str) -> Path | None:
    return None


@dataclass(frozen=True)
class Platform:
    """What the engine's own Device needs to know of one platform: its name on the device line
    (`DevicePlatform`), its folders as (key, from the home folder), where the system says it keeps
    a folder for the account when that isn't there (`located`), the places off-limits there
    beyond `SECRETS` and `EVERYWHERE` (`secrets` at any depth, `off_limits` at a root, as theirs
    are), whether its file names ignore case, and what the user calls the computer where its host
    name means nothing to them (`computer`)."""

    said: str
    folders: tuple[tuple[str, str], ...]
    secrets: tuple[str, ...]
    off_limits: tuple[str, ...]
    ignores_case: bool = False
    located: Callable[[str], Path | None] = _nowhere
    computer: str | None = None


# The places off-limits on every platform, the Mac app's Files included
# (desktop/src/main/mac-files/off-limits.ts), which reads the same list.
_SHARED = json.loads((Path(__file__).parent / "off_limits.json").read_text())


def names_listed(listed: object) -> tuple[str, ...]:
    """A list of off_limits.json as names, refusing any other shape: a string read as a list would
    turn into single letters."""
    names = cast(list[object], listed) if isinstance(listed, list) else None
    if names is None or not all(isinstance(name, str) for name in names):
        raise ValueError(f"off_limits.json lists names as strings, not {listed!r}")
    return tuple(cast(list[str], names))


# Off-limits on every platform wherever they are, at any depth of the home folder or a folder
# Files reads (a copy of a home among the user's documents): where keys and sign-ins are kept, by
# names nothing else uses.
SECRETS: tuple[str, ...] = names_listed(_SHARED["secrets"])

# Off-limits on every platform at the root of the home folder and of each folder Files reads, by
# names a project uses too: Docker's and Atlas's own folders, and what a shell runs as it starts
# (a file put there would run as the user).
EVERYWHERE: tuple[str, ...] = names_listed(_SHARED["at_roots"])

PLATFORMS: Mapping[str, Platform] = {
    "linux": Platform(
        said="linux",
        folders=(("desktop", "Desktop"), ("documents", "Documents"), ("downloads", "Downloads")),
        secrets=(
            # Browsers' profiles: saved passwords, cookies and sign-ins.
            ".mozilla",
            ".config/google-chrome",
            ".config/chromium",
            ".config/BraveSoftware",
            ".config/microsoft-edge",
            ".config/vivaldi",
            ".config/opera",
            # Password managers and the desktop's keyring.
            ".config/1Password",
            ".config/Bitwarden",
            ".config/keepassxc",
            ".local/share/keyrings",
            ".local/share/kwalletd",
        ),
        off_limits=(
            # What the desktop starts on its own at login.
            ".config/autostart",
            ".config/systemd",
        ),
    ),
    "win32": Platform(
        said="windows",
        folders=(("desktop", "Desktop"), ("documents", "Documents"), ("downloads", "Downloads")),
        # Apps' own data, never the user's documents: browsers' profiles (Chrome, Edge, Firefox,
        # Brave), DPAPI's keys and Credential Manager's files (Microsoft\Protect, Credentials,
        # Vault), password managers' data, what starts at sign-in, and Atlas's own install. At any
        # depth, as Linux's browser profiles are: a copy of an old PC's profile among the user's
        # documents carries its sign-ins too.
        secrets=("AppData",),
        off_limits=(),
        ignores_case=True,
        located=windows_folders.known,
        # Windows names a PC it set up itself DESKTOP-7H3K2LQ or the like.
        computer="This PC",
    ),
}

# Each folder's name as the user knows it.
NAMES: Mapping[str, str] = {
    "desktop": "Desktop",
    "documents": "Documents",
    "downloads": "Downloads",
    "mounted": "Mounted documents",
}
MOUNTED = "mounted"

# Names of files that are keys and secrets, each matching a whole name (off-limits.ts's
# SECRET_NAME_PATTERNS): SSH keys, certificates' private halves, .env files. Not `.key`, which is
# Keynote's.
SECRET_NAMES = tuple(
    re.compile(f"^{pattern}$", re.IGNORECASE)
    for pattern in (r"id_(rsa|dsa|ecdsa|ed25519)[^/]*", r"[^/]*\.(pem|p12|pfx)", r"\.env(\.[^/]*)?")
)


def owns_files_here(platform: str) -> bool:
    """Whether the engine's own Device answers for this computer's files: a Self-hosted Atlas (no
    gateway serves it, so it runs on the user's own computer, never on Esoteria's server) on a
    platform with no Mac app to ask."""
    return platform in PLATFORMS and config_profile.self_hosted()


def computer_platform(platform: str, kernel: str) -> str:
    """The platform of the computer whose files the engine reads on `platform`, as the device line
    names it, by its kernel's release (`platform.release()`): Linux, or Windows where that kernel
    is Microsoft's (WSL, and Docker Desktop on Windows), whose folders are a PC's."""
    if "microsoft" in kernel.lower():
        return "windows"
    return PLATFORMS[platform].said


def account_home() -> Path:
    """The account's own home folder, never read from HOME or USERPROFILE: a stand-in (a verify
    run's) still guards the real one."""
    try:
        import pwd
    except ImportError:
        return windows_folders.known("profile") or Path.home()
    return Path(pwd.getpwuid(os.getuid()).pw_dir)


def home() -> Path:
    """The home folder whose Desktop, Documents and Downloads Files reads: config.yaml's
    `files: home:` when it names one (the user's own where the engine runs as a service user, a
    verify run's stand-in), else HOME."""
    named = (_setting() or {}).get("home")
    return Path(str(named)).expanduser() if named else Path.home()


def of(platform: str, home: Path) -> tuple[Folder, ...] | None:
    """The folders the engine reads on `platform` with `home` the user's home folder, the mounted
    documents last; None where it reads none itself (a Mac). In the account's own home a folder is
    where the system says it keeps it, if it says; a stand-in home's are under it."""
    known = PLATFORMS.get(platform)
    if known is None:
        return None
    own = _same_folder(home, account_home())
    return (
        *(
            Folder(key, NAMES[key], (own and known.located(key)) or home / below)
            for key, below in known.folders
        ),
        Folder(MOUNTED, NAMES[MOUNTED], paths.mounted_documents()),
    )


def _same_folder(one: Path, other: Path) -> bool:
    return os.path.normcase(os.path.realpath(one)) == os.path.normcase(os.path.realpath(other))


def shown(key: str) -> str:
    """Where the folder `key` is as the engine's own Device names it, on the computer it runs on:
    from `~` under the home folder (`home`), else where it is."""
    folders = of(sys.platform, home()) or ()
    path = next((folder.path for folder in folders if folder.key == key), None)
    if path is None:
        return f"~/{NAMES.get(key, key)}"
    try:
        return f"~/{path.relative_to(home()).as_posix()}"
    except ValueError:
        return str(path)


def nothing_to_read(computer: str, said: str) -> str:
    """Why Files has nothing to read on `computer`, the one the engine runs on (`said` its platform
    as the device line names it), and where the user switches its folders on, for the model."""
    known = next((p for p in PLATFORMS.values() if p.said == said), PLATFORMS["linux"])
    folders = [f"~/{below}" for _, below in known.folders]
    named = f"{', '.join(folders[:-1])} and {folders[-1]}"
    return (
        f"Files has no folder to read on {computer}, the computer Atlas runs on: {named} are"
        f" switched off in Atlas's settings file ({paths.config_file()}, under files:) or aren't"
        " there. The user can switch them on there, or, in Docker, mount their documents at"
        f" {paths.mounted_documents()}."
    )


def switched_on(folders: tuple[Folder, ...]) -> tuple[Folder, ...]:
    """Those of `folders` config.yaml's `files:` leaves on: each is on unless it says `off`, and
    `files: false` turns them all off."""
    said = _setting()
    if said is None:
        return ()
    return tuple(folder for folder in folders if said.get(folder.key) is not False)


def _setting() -> dict[str, object] | None:
    """config.yaml's `files:`; None for `files: false`, which switches every folder off."""
    switches = load(paths.config_file()).get("files")
    if switches is False:
        return None
    return cast(dict[str, object], switches) if isinstance(switches, dict) else {}


@dataclass(frozen=True)
class OffLimits:
    """Whether a real path (links followed) is off-limits: below a secret place at any depth, in
    one of the places off-limits at the root of the home folder, the account's own home or a
    folder Files reads or where such a place links to, in Atlas's own folder but for the
    documents mounted in it, or named as a key is."""

    roots: tuple[str, ...]
    # Each secret place by its first name, then the names after it (`.config/gcloud`).
    secrets: Mapping[str, tuple[tuple[str, ...], ...]]
    mounted: str | None
    atlas_home: str
    fold: Callable[[str], str]

    @classmethod
    def of(cls, platform: str, home: Path, *, account_home: Path) -> "OffLimits":
        """For `platform`, with `home` the home folder the engine reads from and `account_home`
        the account's own (a stand-in HOME still guards the real one)."""
        known = PLATFORMS[platform]
        fold: Callable[[str], str] = str.lower if known.ignores_case else str
        secrets = SECRETS + known.secrets
        places = secrets + EVERYWHERE + known.off_limits
        folders = of(platform, home) or ()
        bases = dict.fromkeys((home, account_home, *(folder.path for folder in folders)))
        # Each place where it really is too: a ~/.ssh that links into ~/Documents keeps its
        # target off-limits.
        roots = tuple(
            dict.fromkeys(
                fold(where)
                for base in bases
                for place in places
                for where in (
                    str(Path(os.path.realpath(base)) / place),
                    os.path.realpath(Path(base) / place),
                )
            )
        )
        atlas_home = os.path.realpath(paths.atlas_home())
        mount = paths.mounted_documents()
        # A mount that is a link could lead anywhere in Atlas's own folder, its keys among them.
        real_mount = os.path.realpath(mount)
        mounted = (
            fold(real_mount)
            if mount.is_dir() and not mount.is_symlink() and _within(real_mount, atlas_home)
            else None
        )
        if mounted is not None:
            # ~/.atlas holds the documents mounted in it; Atlas's own folder guards the rest.
            roots = tuple(root for root in roots if not _within(mounted, root))
        by_first: dict[str, list[tuple[str, ...]]] = {}
        for secret in secrets:
            first, *rest = fold(secret).split("/")
            by_first.setdefault(first, []).append(tuple(rest))
        return cls(
            roots,
            {first: tuple(rests) for first, rests in by_first.items()},
            mounted,
            fold(atlas_home),
            fold,
        )

    def __call__(self, real: str) -> bool:
        name = os.path.basename(real)
        if any(secret.match(name) for secret in SECRET_NAMES):
            return True
        path = self.fold(real)
        if self._below_a_secret(path) or any(_within(path, root) for root in self.roots):
            return True
        if self.mounted is not None and _within(path, self.mounted):
            return False
        return _within(path, self.atlas_home)

    def _below_a_secret(self, path: str) -> bool:
        names = path.split(os.sep)
        return any(
            tuple(names[at + 1 : at + 1 + len(rest)]) == rest
            for at, name in enumerate(names)
            for rest in self.secrets.get(name, ())
        )


def _within(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)
