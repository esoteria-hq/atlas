"""Storage accounting, reserve admission, and disk-pressure episode tracking; the provisioned
bounded disk (mounted at `/data/projects`, its historical name) has a kernel byte cap."""

import contextlib
import json
import os
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

from cloud_computer.files import FileRefusal

CAPACITY = Path("/data/project-capacity")
_GIB = 1024**3
_MIB = 1024**2
_SOFT_ENTER_CAP = 2 * _GIB
_SOFT_EXIT_CAP = 3 * _GIB
_HARD_ENTER_CAP = 512 * _MIB
_HARD_EXIT_CAP = 768 * _MIB
_MAX_SCAN_ENTRIES = 50_000

type DiskPressure = Literal["ok", "soft", "hard"]


@dataclass(frozen=True)
class LargestEntry:
    path: str
    bytes: int
    kind: Literal["file", "folder"]


@dataclass(frozen=True)
class DiskSnapshot:
    used_bytes: int
    limit_bytes: int
    warning: bool
    free_bytes: int
    total_bytes: int
    pressure: DiskPressure
    episode_id: str | None
    largest: tuple[LargestEntry, ...]


class Storage:
    def __init__(self, data: Path) -> None:
        self.data = data
        self.policy_file = data / "capability-limits.json"
        self.pressure_file = data / "disk-pressure.json"
        self.project_bytes = int(CAPACITY.read_text()) if CAPACITY.exists() else 10 * _GIB
        self.free_bytes = _GIB
        self._pressure: DiskPressure
        self._episode_id: str | None
        self._pressure, self._episode_id = self._load_pressure()
        self.refresh()

    def refresh(self) -> None:
        if self.policy_file.exists():
            policy = json.loads(self.policy_file.read_text())
            self.project_bytes, self.free_bytes = policy["project_bytes"], policy["free_bytes"]

    def configure(self, project_bytes: int, free_bytes: int) -> None:
        if CAPACITY.exists() and int(CAPACITY.read_text()) != project_bytes:
            raise FileRefusal(
                "Storage capacity differs from the provisioned disk. Capacity cha"
                "nges require offline maintenance; files remain."
            )
        policy = {"project_bytes": project_bytes, "free_bytes": free_bytes}
        temporary = self.policy_file.with_suffix(".next")
        temporary.write_text(json.dumps(policy))
        # Only a cloud computer sets one; Windows has no `grp`, and Atlas's Chrome imports this.
        import grp

        with contextlib.suppress(KeyError):
            os.chown(temporary, -1, grp.getgrnam("cc-shared").gr_gid)
        os.chmod(temporary, 0o640)
        temporary.replace(self.policy_file)
        self.refresh()

    def used(self) -> int:
        total = 0
        for parent, folders, files in os.walk(self.data / "projects", followlinks=False):
            folders[:] = [name for name in folders if not (Path(parent) / name).is_symlink()]
            for name in files:
                with contextlib.suppress(FileNotFoundError):
                    total += (Path(parent) / name).lstat().st_size
        return total

    def sample(self) -> DiskSnapshot:
        used = self.used()
        usage = shutil.disk_usage(self.data)
        prior_pressure, prior_episode = self._pressure, self._episode_id
        pressure = _next_pressure(prior_pressure, usage.free, usage.total)
        if pressure == "ok":
            episode_id = None
        elif prior_pressure == "ok" or not prior_episode:
            episode_id = uuid.uuid4().hex
        else:
            episode_id = prior_episode
        self._pressure, self._episode_id = pressure, episode_id
        if (pressure, episode_id) != (prior_pressure, prior_episode):
            self._save_pressure(pressure, episode_id)
        largest = self.largest_in_home() if pressure != "ok" else ()
        return DiskSnapshot(
            used_bytes=used,
            limit_bytes=self.project_bytes,
            warning=used >= self.project_bytes * 0.8 or pressure != "ok",
            free_bytes=usage.free,
            total_bytes=usage.total,
            pressure=pressure,
            episode_id=episode_id,
            largest=largest,
        )

    def largest_in_home(self, limit: int = 5) -> tuple[LargestEntry, ...]:
        home = self.data / "home"
        if not home.is_dir() or home.is_symlink():
            return ()
        budget = [_MAX_SCAN_ENTRIES]
        entries: list[LargestEntry] = []
        with contextlib.suppress(OSError), os.scandir(home) as scanned:
            for item in scanned:
                if item.is_symlink():
                    continue
                if item.is_dir(follow_symlinks=False):
                    size = _dir_size(Path(item.path), budget)
                    if size > 0:
                        entries.append(LargestEntry(item.name, size, "folder"))
                elif item.is_file(follow_symlinks=False):
                    with contextlib.suppress(OSError):
                        size = item.stat(follow_symlinks=False).st_size
                        if size > 0:
                            entries.append(LargestEntry(item.name, size, "file"))
        entries.sort(key=lambda each: (-each.bytes, each.path))
        return tuple(entries[:limit])

    def admit(self, size: int = 0) -> None:
        self.refresh()
        if shutil.disk_usage(self.data).free - size < self.free_bytes:
            raise FileRefusal(
                "Cloud storage is full or at its free-space reserve. Saved files remain."
            )
        project_root = self.data / "projects"
        if project_root.exists() and shutil.disk_usage(project_root).free - size < self.free_bytes:
            raise FileRefusal("Cloud file storage reached its reserve. Saved files remain.")

    def _load_pressure(self) -> tuple[DiskPressure, str | None]:
        if not self.pressure_file.is_file():
            return "ok", None
        try:
            saved: object = json.loads(self.pressure_file.read_text())
        except (OSError, ValueError):
            return "ok", None
        data = cast(dict[str, object], saved) if isinstance(saved, dict) else {}
        pressure = data.get("pressure")
        episode = data.get("episode_id")
        clean_episode = episode if isinstance(episode, str) and episode else None
        if pressure == "soft":
            return "soft", clean_episode
        if pressure == "hard":
            return "hard", clean_episode
        return "ok", None

    def _save_pressure(self, pressure: DiskPressure, episode_id: str | None) -> None:
        payload = json.dumps({"pressure": pressure, "episode_id": episode_id})
        temporary = self.pressure_file.with_suffix(".next")
        with contextlib.suppress(OSError):
            temporary.write_text(payload)
            temporary.replace(self.pressure_file)


def _next_pressure(current: DiskPressure, free: int, total: int) -> DiskPressure:
    if total <= 0:
        return "ok"
    soft_enter = min(int(total * 0.15), _SOFT_ENTER_CAP)
    hard_enter = min(int(total * 0.05), _HARD_ENTER_CAP)
    soft_exit = min(int(total * 0.22), _SOFT_EXIT_CAP)
    hard_exit = min(int(total * 0.08), _HARD_EXIT_CAP)
    if current == "ok":
        return "hard" if free <= hard_enter else "soft" if free <= soft_enter else "ok"
    if current == "soft":
        return "hard" if free <= hard_enter else "ok" if free >= soft_exit else "soft"
    return "ok" if free >= soft_exit else "soft" if free >= hard_exit else "hard"


def _dir_size(root: Path, budget: list[int]) -> int:
    total = 0
    stack = [root]
    while stack and budget[0] > 0:
        folder = stack.pop()
        with contextlib.suppress(OSError), os.scandir(folder) as scanned:
            for item in scanned:
                if budget[0] <= 0:
                    break
                budget[0] -= 1
                if item.is_symlink():
                    continue
                if item.is_dir(follow_symlinks=False):
                    stack.append(Path(item.path))
                elif item.is_file(follow_symlinks=False):
                    with contextlib.suppress(OSError):
                        total += item.stat(follow_symlinks=False).st_size
    return total
