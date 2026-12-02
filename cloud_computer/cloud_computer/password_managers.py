"""The user's password managers' own state, kept once for every task's browser.

1Password and Bitwarden are browser extensions, and each keeps its sign-in in its own storage in
the Chrome profile: chrome.storage (`Local Extension Settings/<id>`, `Sync Extension Settings/<id>`)
and IndexedDB (`IndexedDB/chrome-extension_<id>_0.indexeddb.*`). Saved sign-ins carry a site's
cookies and local storage, not these, and every task has its own profile. So the store keeps a copy
of each manager's folders: a starting browser gets the latest copy before Chrome opens its profile,
and the copy is replaced from a browser at Hand back (the user signed in there) and as it closes.

A copy is taken from a running Chrome only while none of its files changed during the copy, which
is what Chrome itself finds after a crash at that moment (LevelDB drops a half-written last record).
A browser writes back only when its copy differs from what it loaded, and only if no other browser
wrote since it loaded, unless the user worked in it with Take over: so a browser that started before
the user signed in can't sign the manager out again, and the user's own sign-in always wins.

The unlock is not carried: both managers keep it in the browser's memory (chrome.storage.session),
so each browser starts locked unless the user set the manager never to lock with its own setting
(Bitwarden's vault timeout Never keeps its key in chrome.storage.local, which is here; 1Password has
no such setting without its desktop app). Only the service's own user reads and writes the store,
as the saved sign-ins (`sign_ins.STORE_FOLDER`): no command does. See
`docs/adr/2026-10-29-password-managers-are-signed-in-once-for-every-task.md` and
`docs/adr/2026-11-15-commands-never-read-the-saved-sign-ins.md`.
"""

import asyncio
import contextlib
import hashlib
import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from cloud_computer.contracts_password_managers import ManagerName
from cloud_computer.sign_ins import STORE_FILE, STORE_FOLDER, keep_mode

# The managers Chrome runs, by their Chrome Web Store IDs (infra/cloud-computer/extensions.py).
MANAGERS: dict[ManagerName, str] = {
    "1password": "aeblfdkhhhdcdjpifhhbdiojplfjncoa",
    "bitwarden": "nngceckbapebfimnlniiiahkandclblb",
}
# LevelDB's lock and its human-readable log are Chrome's own while it runs, never the data.
_NOT_STATE = frozenset({"LOCK", "LOG", "LOG.old"})
_COPY_TRIES = 5


@dataclass(frozen=True)
class Loaded:
    """What one browser holds of a manager: the store's copy it loaded (`generation`, 0 for none)
    and a digest of the folders as it last loaded or wrote them."""

    generation: int
    digest: str


def storage_folders(ext_id: str) -> tuple[str, ...]:
    """Where in a Chrome profile an extension keeps its own storage."""
    return (
        f"Default/Local Extension Settings/{ext_id}",
        f"Default/Sync Extension Settings/{ext_id}",
        f"Default/IndexedDB/chrome-extension_{ext_id}_0.indexeddb.leveldb",
        f"Default/IndexedDB/chrome-extension_{ext_id}_0.indexeddb.blob",
    )


class ManagerStates:
    """The per-user store on the data disk; one per service, shared by every task's browser."""

    def __init__(self, data: Path) -> None:
        self._folder = data / "password-managers"
        self._folder.mkdir(mode=STORE_FOLDER, parents=True, exist_ok=True)
        keep_mode(self._folder, STORE_FOLDER)
        self._writing = asyncio.Lock()
        for manager in self._folder.iterdir():
            if manager.is_dir():
                _keep_only_current(manager)

    def in_use(self, ext_id: str) -> bool:
        """Whether the user connected this manager: then every task's browser loads it."""
        return (self._folder / ext_id / "in-use").exists()

    def use(self, ext_id: str) -> None:
        """The user is connecting this manager: from now on every task's browser loads it."""
        folder = self._folder / ext_id
        folder.mkdir(mode=STORE_FOLDER, exist_ok=True)
        (folder / "in-use").touch(mode=STORE_FILE)

    def left_out(self) -> frozenset[str]:
        """The managers no task's browser loads as it starts: those the user hasn't connected,
        so a manager nobody uses costs no browser its start-up time, its tabs or its menus."""
        return frozenset(ext_id for ext_id in MANAGERS.values() if not self.in_use(ext_id))

    async def load_into(self, profile: Path) -> dict[str, Loaded]:
        """Put the store's copy of each manager into `profile`, which no Chrome has open; what the
        profile then holds of each, for its later `write_back`."""
        async with self._writing:
            return await asyncio.to_thread(self._load_into, profile)

    def _load_into(self, profile: Path) -> dict[str, Loaded]:
        loaded: dict[str, Loaded] = {}
        for ext_id in MANAGERS.values():
            generation = _current(self._folder / ext_id)
            if generation:
                copy = self._folder / ext_id / str(generation)
                for relative in storage_folders(ext_id):
                    shutil.rmtree(profile / relative, ignore_errors=True)
                    if (copy / relative).is_dir():
                        (profile / relative).parent.mkdir(parents=True, exist_ok=True)
                        shutil.copytree(copy / relative, profile / relative)
            loaded[ext_id] = Loaded(generation, _digest(profile, ext_id))
        return loaded

    async def write_back(
        self, profile: Path, loaded: dict[str, Loaded], *, theirs: bool
    ) -> dict[str, Loaded]:
        """Keep each manager's state from `profile` (its Chrome running or closed) where it
        changed since `loaded`: when no other browser wrote since, or always when the user worked
        in this browser (`theirs`). What this browser now holds, for its next write."""
        async with self._writing:
            return await asyncio.to_thread(self._write_back, profile, loaded, theirs)

    def _write_back(
        self, profile: Path, loaded: dict[str, Loaded], theirs: bool
    ) -> dict[str, Loaded]:
        held = dict(loaded)
        for ext_id in MANAGERS.values():
            before = loaded.get(ext_id, Loaded(0, ""))
            folder = self._folder / ext_id
            folder.mkdir(mode=STORE_FOLDER, exist_ok=True)
            generation = _current(folder)
            if not theirs and generation != before.generation:
                continue
            staging = Path(tempfile.mkdtemp(dir=folder, prefix=".staging-"))
            try:
                if not _copied(profile, ext_id, staging):
                    continue
                digest = _digest(staging, ext_id)
                if digest == before.digest:
                    continue
                _store_modes(staging)
                # On disk whole before `current` names it, or a crash could name a torn copy.
                _flush(staging)
                staging.rename(folder / str(generation + 1))
                _flush_folder(folder)
                _make_current(folder, generation + 1)
                held[ext_id] = Loaded(generation + 1, digest)
            finally:
                shutil.rmtree(staging, ignore_errors=True)
                _keep_only_current(folder)
        return held


def _copied(profile: Path, ext_id: str, into: Path) -> bool:
    """Copy the extension's folders from `profile` into `into`, unchanged while copied."""
    for _ in range(_COPY_TRIES):
        before = _listing(profile, ext_id)
        with contextlib.suppress(OSError):
            for relative in storage_folders(ext_id):
                shutil.rmtree(into / relative, ignore_errors=True)
                if (profile / relative).is_dir():
                    (into / relative).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copytree(
                        profile / relative,
                        into / relative,
                        ignore=lambda _, names: [name for name in names if name in _NOT_STATE],
                    )
            if _listing(profile, ext_id) == before:
                return True
    return False


def _listing(profile: Path, ext_id: str) -> list[tuple[str, int, int]]:
    found: list[tuple[str, int, int]] = []
    for relative in storage_folders(ext_id):
        for file in sorted((profile / relative).rglob("*")):
            if file.is_file() and file.name not in _NOT_STATE:
                with contextlib.suppress(OSError):
                    seen = file.stat()
                    found.append((str(file.relative_to(profile)), seen.st_size, seen.st_mtime_ns))
    return found


def _digest(root: Path, ext_id: str) -> str:
    """A digest of the extension's state under `root` (a profile or a copy)."""
    digest = hashlib.sha256()
    for relative in storage_folders(ext_id):
        for file in sorted((root / relative).rglob("*")):
            if file.is_file() and file.name not in _NOT_STATE:
                digest.update(str(file.relative_to(root)).encode() + b"\0")
                with contextlib.suppress(OSError):
                    digest.update(file.read_bytes())
                digest.update(b"\0")
    return digest.hexdigest()


def _store_modes(root: Path) -> None:
    keep_mode(root, STORE_FOLDER)
    for found in root.rglob("*"):
        keep_mode(found, STORE_FOLDER if found.is_dir() else STORE_FILE)


def _flush(root: Path) -> None:
    """Flush every file and folder under `root`, and `root` itself, to disk."""
    for found in sorted(root.rglob("*"), reverse=True):
        if found.is_dir():
            _flush_folder(found)
        else:
            descriptor = os.open(found, os.O_RDONLY | os.O_NOFOLLOW)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
    _flush_folder(root)


def _flush_folder(folder: Path) -> None:
    descriptor = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _current(folder: Path) -> int:
    """The generation of the manager's copy the store holds, 0 for none."""
    with contextlib.suppress(OSError, ValueError):
        return int((folder / "current").read_text())
    return 0


def _make_current(folder: Path, generation: int) -> None:
    """Name `generation` the current copy, whole or not at all, kept on disk before returning."""
    staged = folder / "current.next"
    with staged.open("w") as file:
        file.write(str(generation))
        file.flush()
        os.fsync(file.fileno())
    os.chmod(staged, STORE_FILE)
    os.replace(staged, folder / "current")
    _flush_folder(folder)


def _keep_only_current(folder: Path) -> None:
    """Remove the copies the current one replaced and any a stopped write left half made."""
    current = str(_current(folder))
    for found in folder.iterdir():
        if found.is_dir() and found.name != current:
            shutil.rmtree(found, ignore_errors=True)
