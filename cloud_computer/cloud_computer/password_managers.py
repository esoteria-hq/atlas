"""The user's password managers' own state, kept once for every task's browser
(docs/adr/2026-10-29-password-managers-are-signed-in-once-for-every-task.md,
docs/adr/2026-11-15-commands-never-read-the-saved-sign-ins.md).

Both managers keep their unlock in chrome.storage.session, so each browser starts locked.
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
        """The managers no task's browser loads as it starts: those the user hasn't connected."""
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
    """Copy the extension's folders while none changed: LevelDB drops a torn last record."""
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
    with contextlib.suppress(OSError, ValueError):
        return int((folder / "current").read_text())
    return 0


def _make_current(folder: Path, generation: int) -> None:
    staged = folder / "current.next"
    with staged.open("w") as file:
        file.write(str(generation))
        file.flush()
        os.fsync(file.fileno())
    os.chmod(staged, STORE_FILE)
    os.replace(staged, folder / "current")
    _flush_folder(folder)


def _keep_only_current(folder: Path) -> None:
    current = str(_current(folder))
    for found in folder.iterdir():
        if found.is_dir() and found.name != current:
            shutil.rmtree(found, ignore_errors=True)
