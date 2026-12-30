"""files.write, files.patch and files.change for chat, answered by the engine's own Device on
Windows and Linux: nothing is overwritten or removed without going to OS Trash first."""

import base64
import binascii
import ctypes
import errno
import hashlib
import os
import re
import secrets
import shutil
import urllib.parse
from collections import deque
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any, Literal

from atlas.api.contracts.mac_files import (
    FilesChangeParams,
    FilesChangeResult,
    FilesPatchParams,
    FilesPatchResult,
    FilesWriteParams,
    FilesWriteResult,
)
from atlas.api.engine_file_reach import Reach, a_link, off_limits, resolve
from atlas.devices.devices import Refused
from atlas.devices.local_folders import (
    _within,  # pyright: ignore[reportPrivateUsage] - shared path boundary check
)

if TYPE_CHECKING:
    from atlas.api.engine_files import EngineFiles

# Bounded BFS cap before moving, copying, renaming, or trashing a folder.
MOST_LOOKED = 100_000
MOST_PATCH_BYTES = 10 * 1024 * 1024
_UPLOAD_RE = re.compile(r"^[0-9a-f]{8,64}$")
_HOME_FOLDERS = (
    "Desktop",
    "Documents",
    "Downloads",
    "Library",
    "Applications",
    "Movies",
    "Music",
    "Pictures",
    "Public",
)
_STARTUP_UNDER_HOME = (
    ".bashrc",
    ".bash_profile",
    ".bash_login",
    ".profile",
    ".zshrc",
    ".zshenv",
    ".zprofile",
    ".zlogin",
    ".config/autostart",
    ".config/systemd",
    ".local/share/systemd",
    "AppData/Roaming/Microsoft/Windows/Start Menu/Programs/Startup",
    "Start Menu/Programs/Startup",
)
_STARTUP_SYSTEM = (
    "/etc/profile",
    "/etc/profile.d",
    "/etc/xdg/autostart",
    "/etc/systemd",
)

type _Unchanged = Literal["holds_secrets", "too_big", "unreadable", "holds_unreadable"]


def patch(
    files: "EngineFiles", params: FilesPatchParams, *, most_looked: int | None = None
) -> FilesPatchResult:
    """Replace exact text in a UTF-8 file in place, putting a backup copy in OS Trash first."""
    limit = MOST_LOOKED if most_looked is None else most_looked
    if not params.old_string:
        raise Refused("bad_request", "old_string must not be empty.")
    reach = files.reach()
    whole_disk = files.whole_disk_chat(requested=params.whole_disk)
    real = resolve(reach, params.path, files.name, whole_disk=whole_disk)
    shown = reach.shown(real)
    _check_changeable(reach, files, real)
    if (why := _why_left_as_is(reach, real, limit)) is not None:
        raise _refusal(why, shown, limit)
    if not os.path.isfile(real):
        raise Refused("bad_request", f"{shown} isn't a file.")
    stats = os.stat(real)
    if stats.st_size > MOST_PATCH_BYTES:
        raise Refused("bad_request", f"{shown} is too large to patch in place.")
    with open(real, "rb") as handle:
        raw = handle.read()
    current_hash = hashlib.sha256(raw).hexdigest()
    if params.fingerprint is not None and params.fingerprint != current_hash:
        raise Refused("changed", f"{shown} changed since Atlas read it.")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise Refused("bad_request", f"{shown} isn't a UTF-8 text file.") from None
    updated, replaced = _apply_replacement(
        text, params.old_string, params.new_string, replace_all=params.replace_all, shown=shown
    )
    partial = os.path.join(
        os.path.dirname(real), f".{os.path.basename(real)}.{secrets.token_hex(8)}.atlas-partial"
    )
    with open(partial, "wb") as handle:
        handle.write(updated.encode("utf-8"))
    try:
        _trash_path(files, real, shown)
        os.replace(partial, real)
    finally:
        _unlink_quiet(partial)
    return FilesPatchResult(
        path=shown,
        replaced=replaced,
        diff=_simple_diff(shown, params.old_string, params.new_string),
        trashed=[shown],
    )


def write(
    files: "EngineFiles", params: FilesWriteParams, *, most_looked: int | None = None
) -> FilesWriteResult:
    """Write a file in chunks, staging beside it and replacing atomically on `end`."""
    limit = MOST_LOOKED if most_looked is None else most_looked
    if not _UPLOAD_RE.fullmatch(params.upload):
        raise Refused("bad_request", "That isn't an upload Atlas began.")
    reach = files.reach()
    whole_disk = files.whole_disk_chat(requested=params.whole_disk)
    named = reach.named(params.path)
    if reach.off_limits(named) or _is_startup_path(reach, named):
        raise off_limits(files.name)
    into = _resolve_folder(reach, os.path.dirname(named), files.name, whole_disk=whole_disk)
    name = os.path.basename(named)
    wanted = _destination(reach, files.name, into, name)
    _check_changeable(reach, files, wanted)
    partial = os.path.join(into, f".{name}.{params.upload}.atlas-partial")
    try:
        data = base64.b64decode(params.data, validate=True)
    except binascii.Error:
        raise Refused("bad_request", "Invalid base64 data.") from None
    if params.offset == 0:
        _drop_partials(into, name)
        with open(partial, "wb") as handle:
            handle.write(data)
    else:
        if _size_of(partial) != params.offset:
            raise Refused("bad_request", "A piece of the file went missing: save it again.")
        with open(partial, "ab") as handle:
            handle.write(data)
    if not params.end:
        return FilesWriteResult(path=reach.shown(wanted), trashed=[])
    staged = _StagedWrite(partial=partial, wanted=wanted, replace=params.replace, most_looked=limit)
    return _finish_write(files, reach, staged)


@dataclass(frozen=True)
class _StagedWrite:
    partial: str
    wanted: str
    replace: bool
    most_looked: int


def _finish_write(files: "EngineFiles", reach: Reach, staged: _StagedWrite) -> FilesWriteResult:
    trashed: list[str] = []
    try:
        if staged.replace and os.path.lexists(staged.wanted):
            if os.path.isdir(staged.wanted) and not a_link(staged.wanted):
                raise Refused(
                    "bad_request", f"{reach.shown(staged.wanted)} is a folder, not a file."
                )
            if (why := _why_left_as_is(reach, staged.wanted, staged.most_looked)) is not None:
                raise _refusal(why, reach.shown(staged.wanted), staged.most_looked)
            shown = reach.shown(staged.wanted)
            _trash_path(files, staged.wanted, shown)
            trashed.append(shown)
            os.replace(staged.partial, staged.wanted)
            return FilesWriteResult(path=shown, trashed=trashed)
        target = _place_free(staged.partial, staged.wanted)
        return FilesWriteResult(path=reach.shown(target), trashed=trashed)
    finally:
        _unlink_quiet(staged.partial)


def _make_folder(
    files: "EngineFiles", reach: Reach, params: FilesChangeParams, *, whole_disk: bool
) -> FilesChangeResult:
    parent = _resolve_folder(reach, params.path, files.name, whole_disk=whole_disk)
    _check_changeable(reach, files, os.path.join(parent, "_"))
    made = _destination(reach, files.name, parent, params.name)
    _check_changeable(reach, files, made)
    if os.path.lexists(made):
        raise Refused("exists", f"{reach.shown(parent)} already holds {os.path.basename(made)}.")
    os.mkdir(made)
    return FilesChangeResult(path=reach.shown(made), trashed=[])


def _trash_replaced_target(
    files: "EngineFiles",
    reach: Reach,
    target: str,
    *,
    replace: bool,
    limit: int,
) -> list[str]:
    if not os.path.lexists(target):
        return []
    if not replace:
        into = os.path.dirname(target)
        raise Refused("exists", f"{reach.shown(into)} already holds {os.path.basename(target)}.")
    shown_target = reach.shown(target)
    if (why := _why_left_as_is(reach, target, limit)) is not None:
        raise _refusal(why, shown_target, limit)
    _trash_path(files, target, shown_target)
    return [shown_target]


def change(
    files: "EngineFiles", params: FilesChangeParams, *, most_looked: int | None = None
) -> FilesChangeResult:
    """Rename, move, copy, trash, or create a folder with safety and Trash checks."""
    limit = MOST_LOOKED if most_looked is None else most_looked
    reach = files.reach()
    whole_disk = files.whole_disk_chat(requested=params.whole_disk)
    if params.action == "make_folder":
        return _make_folder(files, reach, params, whole_disk=whole_disk)
    source = _resolve_entry(reach, params.path, files.name, whole_disk=whole_disk)
    shown_source = reach.shown(source)
    _check_changeable(reach, files, source)
    if (why := _why_left_as_is(reach, source, limit)) is not None:
        raise _refusal(why, shown_source, limit)
    if params.action == "trash":
        _trash_path(files, source, shown_source)
        return FilesChangeResult(path=shown_source, trashed=[shown_source])
    into = (
        os.path.dirname(source)
        if params.action == "rename"
        else _resolve_folder(reach, params.to, files.name, whole_disk=whole_disk)
    )
    new_name = (
        params.name if params.action == "rename" else (params.name or os.path.basename(source))
    )
    target = _destination(reach, files.name, into, new_name)
    _check_changeable(reach, files, target)
    if reach.off_limits.fold(target) == reach.off_limits.fold(source):
        raise Refused("bad_request", f"{shown_source} is already there.")
    if _within(reach.off_limits.fold(target), reach.off_limits.fold(source)):
        raise Refused("bad_request", f"{shown_source} can't go inside itself.")
    trashed = _trash_replaced_target(files, reach, target, replace=params.replace, limit=limit)
    if params.action == "copy":
        _copy_entry(source, target)
    else:
        _move_entry(files, source, target, shown_source)
    return FilesChangeResult(path=reach.shown(target), trashed=trashed)


def _why_left_as_is(reach: Reach, real: str, most_looked: int = MOST_LOOKED) -> _Unchanged | None:
    """Bounded BFS checking whether `real` holds off-limits/startup paths, unreadable folders, or
    more than `most_looked` entries; never follows symlinks."""
    if not os.path.isdir(real) or a_link(real):
        return None
    queue = deque([real])
    looked = 0
    while queue:
        folder = queue.popleft()
        try:
            with os.scandir(folder) as it:
                entries = list(it)
        except OSError:
            return "unreadable" if folder == real else "holds_unreadable"
        for entry in entries:
            looked += 1
            if looked > most_looked:
                return "too_big"
            at = entry.path
            if reach.off_limits(at) or _is_startup_path(reach, at):
                return "holds_secrets"
            if entry.is_dir(follow_symlinks=False):
                queue.append(at)
    return None


def _refusal(why: _Unchanged, shown: str, most_looked: int) -> Refused:
    if why == "holds_secrets":
        return Refused(
            "off_limits",
            f"{shown} holds where passwords and sign-ins are kept, which Atlas never moves.",
        )
    if why == "too_big":
        return Refused(
            "bad_request",
            f"{shown} holds more than {most_looked:,} files and folders, too many for Atlas to"
            " check for where passwords and sign-ins are kept, so Atlas left it as it was.",
        )
    if why == "unreadable":
        return Refused(
            "bad_request",
            f"Atlas can't look inside {shown}, so Atlas can't check it for where passwords and"
            " sign-ins are kept and left it as it was.",
        )
    return Refused(
        "bad_request",
        f"{shown} holds a folder Atlas can't look inside, so Atlas can't check it for where"
        " passwords and sign-ins are kept and left it as it was.",
    )


def _resolve_folder(reach: Reach, path: str | None, computer: str, *, whole_disk: bool) -> str:
    if path is None:
        raise Refused("bad_request", "Say which folder it goes into.")
    real = resolve(reach, path, computer, whole_disk=whole_disk)
    if not os.path.isdir(real):
        raise Refused("bad_request", f"{reach.shown(real)} isn't a folder.")
    return real


def _resolve_entry(reach: Reach, path: str, computer: str, *, whole_disk: bool) -> str:
    """Resolve `path` without following a final symlink: its parent is resolved, and the entry
    itself is checked against off-limits and configured reach."""
    named = reach.named(path)
    if reach.off_limits(named) or _is_startup_path(reach, named):
        raise off_limits(computer)
    if named in {reach.home, os.sep} or os.path.dirname(named) == named:
        return resolve(reach, path, computer, whole_disk=whole_disk)
    parent = resolve(reach, os.path.dirname(named), computer, whole_disk=whole_disk)
    entry = os.path.join(parent, os.path.basename(named))
    if reach.off_limits(entry) or _is_startup_path(reach, entry):
        raise off_limits(computer)
    if not os.path.lexists(entry):
        raise Refused("not_found", f"{path} isn't on {computer}.")
    if not whole_disk:
        root = reach.root_of(entry)
        if root is None:
            raise Refused(
                "bad_request",
                f"{path} isn't in the folders Atlas reads on {computer}: {reach.folder_names()}."
                " Ask the user to move it into one of them.",
            )
        if root.folder.key not in reach.on:
            raise Refused(
                "switched_off",
                f"{root.folder.name} is switched off for Atlas on {computer}"
                " (config.yaml's files:).",
            )
    return entry


def _destination(reach: Reach, computer: str, into: str, name: str | None) -> str:
    if not name or name in {".", ".."} or "/" in name or "\\" in name or "\0" in name:
        raise Refused("bad_request", "Give a name for it, not a path.")
    target = os.path.join(into, name)
    if reach.off_limits(target) or _is_startup_path(reach, target):
        raise off_limits(computer)
    return target


def _check_changeable(reach: Reach, files: "EngineFiles", real: str) -> None:
    fold = reach.off_limits.fold
    folded = fold(real)
    if reach.off_limits(real) or _is_startup_path(reach, real):
        raise off_limits(files.name)
    fixed = {
        fold(os.path.dirname(reach.home)) if os.path.dirname(reach.home) == reach.home else "",
        fold(os.sep),
        fold(reach.home),
        *(fold(os.path.join(reach.home, name)) for name in _HOME_FOLDERS),
        *(fold(root.real) for root in reach.roots),
    }
    drive_root = os.path.dirname(real) == real
    if drive_root or folded in fixed:
        raise Refused(
            "bad_request",
            f"That's one of {files.name}'s own folders, a place to keep files: Atlas changes"
            " what is in it.",
        )
    if _in_obsidian_vault(files, real, reach.home):
        raise Refused(
            "bad_request",
            f"That's in an Obsidian vault on {files.name}: change it with the Obsidian tools.",
        )


def _is_startup_path(reach: Reach, path: str) -> bool:
    fold = reach.off_limits.fold
    folded = fold(path)
    roots = [
        *(fold(os.path.normpath(os.path.join(reach.home, rel))) for rel in _STARTUP_UNDER_HOME),
        *(fold(sys_path) for sys_path in _STARTUP_SYSTEM),
    ]
    return any(_within(folded, root) for root in roots)


def _in_obsidian_vault(files: "EngineFiles", real: str, home: str) -> bool:
    fold = str.lower if files.platform == "win32" else str
    folded = fold(real)
    for vault in files.vault_paths():
        if _within(folded, fold(vault)):
            return True
    current = real if os.path.isdir(real) else os.path.dirname(real)
    stop = os.path.dirname(home)
    while current and current != os.path.dirname(current):
        if os.path.isdir(os.path.join(current, ".obsidian")):
            return True
        if fold(current) == fold(stop):
            break
        current = os.path.dirname(current)
    return False


def _line_matches(source_lines: list[str], old_lines: list[str]) -> list[int]:
    matches: list[int] = []
    index = 0
    limit = len(source_lines) - len(old_lines) + 1
    while index < limit:
        if all(source_lines[index + j].rstrip() == old_lines[j] for j in range(len(old_lines))):
            matches.append(index)
            index += len(old_lines)
        else:
            index += 1
    return matches


def _apply_replacement(
    text: str, old_string: str, new_string: str, *, replace_all: bool, shown: str
) -> tuple[str, int]:
    count = text.count(old_string)
    if count == 1 or (count > 1 and replace_all):
        return text.replace(old_string, new_string), count
    if count > 1:
        raise Refused(
            "bad_request",
            f"old_string matched {count} places in {shown}: add more context or set replace_all.",
        )
    source_lines = text.split("\n")
    old_lines = [line.rstrip() for line in old_string.split("\n")]
    matches = _line_matches(source_lines, old_lines)
    if not matches:
        raise Refused("bad_request", f"old_string wasn't found in {shown}.")
    if len(matches) > 1 and not replace_all:
        raise Refused(
            "bad_request",
            f"old_string matched {len(matches)} places in {shown}: add more context or set"
            " replace_all.",
        )
    replacement = new_string.split("\n")
    out: list[str] = []
    cursor = 0
    for start in matches:
        out.extend(source_lines[cursor:start])
        out.extend(replacement)
        cursor = start + len(old_lines)
    out.extend(source_lines[cursor:])
    return "\n".join(out), len(matches)


def _simple_diff(shown: str, old_string: str, new_string: str) -> str:
    removed = [f"-{line}" for line in old_string.split("\n")]
    added = [f"+{line}" for line in new_string.split("\n")]
    return "\n".join([f"--- {shown}", f"+++ {shown}", *removed, *added])


def _place_free(staged: str, wanted: str) -> str:
    stem, ext = os.path.splitext(wanted)
    n = 1
    while True:
        candidate = wanted if n == 1 else f"{stem} {n}{ext}"
        try:
            os.link(staged, candidate)
        except FileExistsError:
            n += 1
        except OSError as error:
            if error.errno not in {errno.EPERM, errno.EOPNOTSUPP, errno.EXDEV}:
                raise
            if not os.path.lexists(candidate):
                os.replace(staged, candidate)
                return candidate
            n += 1
        else:
            return candidate


def _drop_partials(folder: str, name: str) -> None:
    pattern = re.compile(rf"^\.{re.escape(name)}\.[^./\\]+\.atlas-partial$")
    for entry in os.listdir(folder):
        if pattern.match(entry):
            _unlink_quiet(os.path.join(folder, entry))


def _size_of(path: str) -> int | None:
    try:
        return os.stat(path).st_size
    except OSError:
        return None


def _unlink_quiet(path: str) -> None:
    with suppress(OSError):
        os.unlink(path)


def _copy_entry(source: str, target: str) -> None:
    if a_link(source):
        os.symlink(os.readlink(source), target)
    elif os.path.isdir(source):
        shutil.copytree(source, target, symlinks=True)
    else:
        shutil.copy2(source, target)


def _move_entry(files: "EngineFiles", source: str, target: str, shown: str) -> None:
    try:
        if os.path.isfile(source) and not a_link(source):
            os.link(source, target)
            os.unlink(source)
        else:
            os.rename(source, target)
    except FileExistsError:
        raise Refused(
            "exists", f"{os.path.basename(target)} appeared there meanwhile: Atlas left it."
        ) from None
    except OSError as error:
        if error.errno != errno.EXDEV:
            raise Refused("failed", f"Atlas couldn't move {shown}: {error.strerror}.") from None
        _copy_entry(source, target)
        try:
            _trash_path(files, source, shown)
        except Refused:
            if os.path.isdir(target) and not a_link(target):
                shutil.rmtree(target, ignore_errors=True)
            else:
                _unlink_quiet(target)
            raise


def _trash_path(files: "EngineFiles", target: str, shown: str) -> None:
    """Move `target` to OS Trash (FreeDesktop Trash on Linux, Recycle Bin on Windows). Refuses
    rather than permanently deleting if Trash cannot be used on that mount."""
    if files.trash_handler is not None:
        files.trash_handler(target, shown)
        return
    if files.platform == "win32":
        _trash_windows(target, shown)
    else:
        _trash_freedesktop(files, target, shown)


def _trash_freedesktop(files: "EngineFiles", target: str, shown: str) -> None:
    xdg = os.environ.get("XDG_DATA_HOME")
    trash_dir = (
        os.path.join(xdg, "Trash")
        if xdg
        else os.path.join(os.path.realpath(files.home), ".local", "share", "Trash")
    )
    files_dir = os.path.join(trash_dir, "files")
    info_dir = os.path.join(trash_dir, "info")
    try:
        os.makedirs(files_dir, exist_ok=True)
        os.makedirs(info_dir, exist_ok=True)
        parent_dev = os.stat(os.path.dirname(target)).st_dev
        trash_dev = os.stat(files_dir).st_dev
    except OSError as error:
        raise Refused(
            "failed", f"Atlas couldn't open the Trash folder for {shown}: {error.strerror}."
        ) from None
    if parent_dev != trash_dev:
        raise Refused(
            "bad_request",
            f"Atlas can't move {shown} to the Trash because it is on another filesystem without a"
            " Trash folder, and Atlas won't permanently delete it.",
        )
    base = os.path.basename(target)
    stem, ext = os.path.splitext(base)
    now = datetime.now().strftime(  # noqa: TID251 - FreeDesktop .trashinfo DeletionDate timestamp
        "%Y-%m-%dT%H:%M:%S"
    )
    encoded_path = urllib.parse.quote(target, safe="/")
    info_body = f"[Trash Info]\nPath={encoded_path}\nDeletionDate={now}\n".encode()
    n = 1
    while True:
        trash_name = base if n == 1 else f"{stem}.{n}{ext}"
        info_path = os.path.join(info_dir, f"{trash_name}.trashinfo")
        dest_path = os.path.join(files_dir, trash_name)
        try:
            fd = os.open(info_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            n += 1
            continue
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(info_body)
            if os.path.lexists(dest_path):
                _unlink_quiet(info_path)
                n += 1
                continue
            os.rename(target, dest_path)
        except OSError as error:
            _unlink_quiet(info_path)
            code = "bad_request" if error.errno == errno.EXDEV else "failed"
            raise Refused(
                code,
                f"Atlas couldn't move {shown} to the Trash ({error.strerror}), and won't"
                " permanently delete it.",
            ) from None
        else:
            return


def _trash_windows(target: str, shown: str) -> None:
    """Move `target` to the Windows Recycle Bin via SHFileOperationW (FO_DELETE | FOF_ALLOWUNDO).
    Refuses if Windows cannot move it to the Recycle Bin."""
    windll = getattr(ctypes, "windll", None)
    if windll is None:
        raise Refused(
            "bad_request",
            f"Atlas couldn't move {shown} to the Recycle Bin on this platform, and won't"
            " permanently delete it.",
        )

    class _SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [
            ("hwnd", ctypes.c_void_p),
            ("wFunc", ctypes.c_uint),
            ("pFrom", ctypes.c_wchar_p),
            ("pTo", ctypes.c_wchar_p),
            ("fFlags", ctypes.c_uint16),
            ("fAnyOperationsAborted", ctypes.c_int),
            ("hNameMappings", ctypes.c_void_p),
            ("lpszProgressTitle", ctypes.c_wchar_p),
        ]

    fo_delete = 3
    fof_silent = 0x0004
    fof_noconfirmation = 0x0010
    fof_allowundo = 0x0040
    fof_noerrorui = 0x0400
    fof_wantnuke_warning = 0x4000
    op = _SHFILEOPSTRUCTW(
        hwnd=None,
        wFunc=fo_delete,
        pFrom=target + "\0\0",
        pTo=None,
        fFlags=fof_allowundo
        | fof_noconfirmation
        | fof_noerrorui
        | fof_silent
        | fof_wantnuke_warning,
        fAnyOperationsAborted=0,
        hNameMappings=None,
        lpszProgressTitle=None,
    )
    shell32: Any = windll.shell32
    result = int(shell32.SHFileOperationW(ctypes.byref(op)))
    if result != 0 or op.fAnyOperationsAborted != 0 or os.path.lexists(target):
        raise Refused(
            "bad_request",
            f"Atlas couldn't move {shown} to the Recycle Bin, and won't permanently delete it.",
        )
