"""Moving in: the old folders go into the home folder once, by the engine's move list."""

import base64
import errno
import filecmp
import hashlib
import json
import os
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from cloud_computer.carry import OriginalLeft, SpecialFile, carry_file
from cloud_computer.contracts import MovedIn, MovedSkill, MoveList
from cloud_computer.contracts_base import EARLIER, HOME_FOLDERS, task_digest

BEFORE_TASKS = f"{EARLIER}/before-tasks"
SKILL_ROOTS = ("skills", ".atlas/skills", ".agents/skills")
_SKILL_FILES = 256
_SKILL_FILE_BYTES = 512 * 1024
_SKILL_BYTES = 8 * 1024 * 1024
_MOST_SKILLS = 256

_LEFT_TRIES = 3
_NAMES_THAT_SHADOW_MAC_PATHS = frozenset(
    {"Applications", "Desktop", "Documents", "Library", "Movies", "Music", "Pictures", "Public"}
)


class MoveInterrupted(Exception):
    """A test stopped the move (`MovingIn.interrupt_after`), as a power cut would."""


@dataclass(frozen=True)
class _Step:
    source: str
    target: str
    keep: bool = False


class MovingIn:
    """The move of the old folders on `data` into `home`, once."""

    def __init__(self, data: Path, home: Path) -> None:
        self._data = data
        self._home = home
        self._plan = data / "moving-in.json"
        self.record = data / "moved-in.json"
        self.interrupt_after: int | None = None

    def moved_tasks(self) -> dict[str, str]:
        """Where each moved task's work went, relative to the home folder, by the digest naming
        its old folder; empty before the move."""
        try:
            return dict(json.loads(self.record.read_text())["tasks"])
        except (OSError, ValueError, KeyError):
            return {}

    def move(self, moves: MoveList | dict[str, Any]) -> MovedIn:
        """Follow the move list, or the plan an interrupted move left; nothing when the move
        is recorded. Either way the answer names the tasks of this list whose old folders moved
        and the skills found in the moved Project folders."""
        listed = moves if isinstance(moves, MoveList) else MoveList.model_validate(moves)
        if not self.record.exists():
            plan = self._read(self._plan) or self._planned(listed)
            left: list[str] = []
            for step in plan["steps"]:
                self._follow(_Step(**step), left)
            self._write(self.record, {**plan, "left": left})
            self._plan.unlink(missing_ok=True)
        plan = self._read(self.record) or {}
        projects: dict[str, str] = plan.get("projects", {})
        moved = plan.get("tasks", {})
        return MovedIn(
            skills=self._skills(list(projects.values())),
            projects=projects,
            tasks=[task.task_id for task in listed.tasks if task_digest(task.task_id) in moved],
        )

    def _planned(self, moves: MoveList) -> dict[str, Any]:
        steps: list[_Step] = []
        tasks: dict[str, str] = {}
        moving: set[str] = set()
        for task in moves.tasks:
            tasks.setdefault(task_digest(task.task_id), f"{EARLIER}/{task.name}")
        old_tasks = self._data / "tasks"
        for folder in sorted(old_tasks.iterdir()) if old_tasks.is_dir() else []:
            if not _real_folder(folder) or not any(
                _real_folder(folder / name) for name in ("work", "downloads", "shared")
            ):
                continue
            target = tasks.setdefault(folder.name, f"{EARLIER}/unnamed-{folder.name[:8]}")
            moving.add(folder.name)
            steps += [
                _Step(str(folder / "work"), target),
                _Step(str(folder / "downloads"), f"{target}/downloads"),
                _Step(str(folder / "shared"), f"{target}/shared"),
            ]
        order = {digest: number for number, digest in enumerate(tasks)}
        steps.sort(key=lambda step: order[Path(step.source).parent.name])
        projects: dict[str, str] = {}
        taken = (
            set(HOME_FOLDERS)
            | _NAMES_THAT_SHADOW_MAC_PATHS
            | {entry.name for entry in _entries(self._home)}
        )
        for project in moves.projects:
            folder = self._data / "projects" / project.id
            if not _real_folder(folder):
                continue
            target = _free(project.name, taken)
            taken.add(target)
            projects[project.id] = target
            steps.append(_Step(str(folder), target))
        steps += [
            _Step(str(self._data / "work"), BEFORE_TASKS, keep=True),
            _Step(str(self._data / "downloads"), f"{BEFORE_TASKS}/downloads", keep=True),
            _Step(str(self._data / "shared"), f"{BEFORE_TASKS}/shared", keep=True),
        ]
        plan = {
            "steps": [step.__dict__ for step in steps],
            "tasks": {d: t for d, t in tasks.items() if d in moving},
            "projects": projects,
        }
        self._write(self._plan, plan)
        return plan

    def _follow(self, step: _Step, left: list[str]) -> None:
        source = Path(step.source)
        if step.keep and self._provisioned(source):
            source = source.resolve()
        elif not _real_folder(source):
            return
        try:
            self._merge(source, self._folder(step.target), left)
        except OSError:
            left.append(str(source))
        if not step.keep:
            _remove_emptied(source)

    def move_left(self) -> bool:
        """Try again to move each file or folder the recorded move left, at most `_LEFT_TRIES`
        starts in a row; whether it tried to carry anything."""
        try:
            record = self._read(self.record)
        except (OSError, ValueError):
            return False
        tries = record.get("left_tries", 0) if record else 0
        if not record or not record.get("left") or tries >= _LEFT_TRIES:
            return False
        steps = [_Step(**step) for step in record.get("steps", [])]
        left: list[str] = []
        for stayed in map(Path, record["left"]):
            if not stayed.exists() and not stayed.is_symlink():
                continue
            found = next(
                ((step, below) for step in steps if (below := _below(stayed, step)) is not None),
                None,
            )
            if found is None:
                left.append(str(stayed))
                continue
            step, below = found
            try:
                target = self._folder(PurePosixPath(step.target, *below.parts[:-1]).as_posix())
                if below.parts:
                    self._merge_entry(stayed, target, left)
                else:
                    self._merge(stayed, target, left)
            except (OSError, ValueError, SpecialFile, OriginalLeft):
                left.append(str(stayed))
            _remove_emptied_upward(stayed, below, keep=step.keep)
        self._write(self.record, {**record, "left": left, "left_tries": tries + 1 if left else 0})
        return True

    def _provisioned(self, source: Path) -> bool:
        profile = self._data.resolve() / "projects" / ".profile" / source.name
        return source.is_symlink() and source.resolve() == profile and _real_folder(profile)

    def _folder(self, relative: str) -> Path:
        folder = self._home
        for part in PurePosixPath(relative).parts:
            folder = folder / part
            if not folder.exists() and not folder.is_symlink():
                folder.mkdir(mode=0o770)
            if not _real_folder(folder):
                raise ValueError(f"~/{relative} isn't a folder, so nothing moves into it.")
        return folder

    def _merge(self, source: Path, target: Path, left: list[str]) -> None:
        for entry in sorted(_entries(source)):
            try:
                self._merge_entry(entry, target, left)
            except (OSError, SpecialFile, OriginalLeft):
                left.append(str(entry))

    def _merge_entry(self, entry: Path, target: Path, left: list[str]) -> None:
        here = target / entry.name
        if _real_folder(entry) and _real_folder(here):
            self._merge(entry, here, left)
            _remove_emptied(entry)
            return
        for number in range(10_000):
            named = here if number == 0 else target / _numbered(entry, number)
            if not named.exists() and not named.is_symlink():
                self._rename(entry, named, left)
                return
            if _same_file(entry, named):
                entry.unlink()
                return

    def _rename(self, entry: Path, named: Path, left: list[str]) -> None:
        if self.interrupt_after is not None:
            if self.interrupt_after <= 0:
                raise MoveInterrupted("The move was interrupted.")
            self.interrupt_after -= 1
        try:
            os.rename(entry, named)
        except OSError as error:
            if error.errno != errno.EXDEV:
                raise
            self._carry(entry, named, left)

    def _carry(self, entry: Path, named: Path, left: list[str]) -> None:
        if _real_folder(entry):
            named.mkdir(mode=0o770, exist_ok=True)
            self._merge(entry, named, left)
            _remove_emptied(entry)
        else:
            identity = hashlib.sha256(str(named).encode()).hexdigest()
            carry_file(entry, named, self._data / "moving-in-staging" / identity)

    def _skills(self, projects: list[str]) -> list[MovedSkill]:
        skills: list[MovedSkill] = []
        for project in projects:
            for root in SKILL_ROOTS:
                found = self._home / project / root
                if not _real_folder(found):
                    continue
                for instructions in sorted(found.glob("**/SKILL.md")):
                    package = instructions.parent
                    within = package.relative_to(found).parts
                    if len(within) > 4 or not all(
                        _real_folder(found.joinpath(*within[:n])) for n in range(len(within) + 1)
                    ):
                        continue
                    if (files := _package(package)) is not None and len(skills) < _MOST_SKILLS:
                        skills.append(MovedSkill(files=files))
        return skills

    @staticmethod
    def _read(path: Path) -> dict[str, Any] | None:
        try:
            return json.loads(path.read_text())
        except FileNotFoundError:
            return None

    @staticmethod
    def _write(path: Path, plan: dict[str, Any]) -> None:
        partial = path.with_name(path.name + ".partial")
        partial.write_text(json.dumps(plan))
        # Windows has no `grp`, and Atlas's Chrome imports this module there.
        import grp

        with suppress(KeyError):
            os.chown(partial, -1, grp.getgrnam("cc-shared").gr_gid)
        os.chmod(partial, 0o640)
        os.replace(partial, path)


def _package(package: Path) -> dict[str, str] | None:
    files: dict[str, str] = {}
    total = 0
    for path in sorted(package.rglob("*")):
        if path.is_symlink():
            return None
        if not path.is_file():
            continue
        size = path.stat().st_size
        total += size
        if len(files) >= _SKILL_FILES or size > _SKILL_FILE_BYTES or total > _SKILL_BYTES:
            return None
        files[path.relative_to(package).as_posix()] = base64.b64encode(path.read_bytes()).decode()
    return files


def _below(stayed: Path, step: _Step) -> PurePosixPath | None:
    for source in {Path(step.source), Path(step.source).resolve()}:
        if stayed == source or source in stayed.parents:
            return PurePosixPath(stayed.relative_to(source).as_posix())
    return None


def _entries(folder: Path) -> list[Path]:
    return list(folder.iterdir()) if _real_folder(folder) else []


def _remove_emptied_upward(stayed: Path, below: PurePosixPath, *, keep: bool) -> None:
    upward = [stayed, *stayed.parents][: len(below.parts) + 1]
    for folder in upward[:-1] if keep else upward:
        with suppress(OSError):
            _remove_emptied(folder)


def _remove_emptied(folder: Path) -> None:
    try:
        folder.rmdir()
    except OSError as error:
        if error.errno not in (errno.ENOTEMPTY, errno.EEXIST):
            raise


def _real_folder(path: Path) -> bool:
    return path.is_dir() and not path.is_symlink()


def _free(name: str, taken: set[str]) -> str:
    lowered = {each.lower() for each in taken}
    for number in range(10_000):
        named = name if number == 0 else f"{name} ({number})"
        if named.lower() not in lowered:
            return named
    raise ValueError(f"No free folder name is left for {name!r}.")


def _numbered(entry: Path, number: int) -> str:
    if _real_folder(entry) or not entry.suffix:
        return f"{entry.name} ({number})"
    return f"{entry.stem} ({number}){entry.suffix}"


def _same_file(entry: Path, other: Path) -> bool:
    if entry.is_symlink() or other.is_symlink() or not (entry.is_file() and other.is_file()):
        return False
    return filecmp.cmp(entry, other, shallow=False)
