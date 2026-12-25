"""Git on a temporary index, and how a snapshot's index starts: at `HEAD`, with the file times the
repository's own index holds wherever they can be trusted."""

import os
import re
import shutil
import subprocess
from collections.abc import Mapping
from pathlib import Path

from atlas import paths

_GIT_TIMEOUT_S = 20.0
# A temporary index learns what changed from the files alone, and leaves no shared index in `.git`.
_TEMP_INDEX_CONFIG = tuple(
    part
    for setting in (
        "core.fsmonitor=false",
        "core.untrackedCache=false",
        "core.splitIndex=false",
    )
    for part in ("-c", setting)
)
_UNSEEDABLE_SETTINGS = (
    r"^(core\.(sparsecheckout|safecrlf|autocrlf|eol)|filter\..*\.(clean|process))$"
)
_PERSONAL_SETTINGS = ("HOME", "XDG_CONFIG_HOME")
_NO_CONVERSION = "!crlf !filter !ident !working-tree-encoding"
_CONVERTED_PATHS = (
    ".",
    f":(exclude,attr:!text !eol {_NO_CONVERSION})",
    f":(exclude,attr:text=auto {_NO_CONVERSION})",
    f":(exclude,attr:-text {_NO_CONVERSION})",
)
# One entry of `git ls-files -s -z --debug`: what `update-index` takes back, then mode, object,
# path, change and modification times (seconds, nanoseconds), size and flags.
_INDEX_ENTRY_RE = re.compile(
    rb"((\d{6}) ([0-9a-f]+) 0\t([^\0]+)\0)"
    rb"  ctime: (\d+):(\d+)\n  mtime: (\d+):(\d+)\n  dev: .*\n  uid: .*\n"
    rb"  size: (\d+)\tflags: ([0-9a-f]+)\n"
)
_FILE_MODES = {b"100644", b"100755", b"120000"}
# FAT and exFAT drives keep no change time and give the edit time, in steps of 10 ms or more.
_COARSE_STEP_NS = 10_000_000


def _git_env(index_file: str | None = None) -> dict[str, str]:
    env = {
        **paths.program_environment(),
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_OPTIONAL_LOCKS": "0",
        "LC_ALL": "C",
    }
    if index_file is not None:
        env["GIT_INDEX_FILE"] = index_file
    return env


def _git_command(args: tuple[str, ...], index_file: str | None) -> list[str]:
    config = _TEMP_INDEX_CONFIG if index_file is not None else ()
    return ["git", "-c", "core.quotePath=false", "-c", "color.ui=never", *config, *args]


def run_git(
    root: Path, *args: str, index_file: str | None = None, env: Mapping[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        _git_command(args, index_file),
        cwd=root,
        env={**_git_env(index_file), **(env or {})},
        shell=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=_GIT_TIMEOUT_S,
        check=False,
    )


def run_git_bytes(
    root: Path, *args: str, index_file: str | None = None, stdin: bytes = b""
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        _git_command(args, index_file),
        cwd=root,
        env=_git_env(index_file),
        shell=False,
        input=stdin,
        capture_output=True,
        timeout=_GIT_TIMEOUT_S,
        check=False,
    )


def _settings_that_forbid_seeding(repo_root: Path) -> subprocess.CompletedProcess[str]:
    """Read with the user's own git settings too, which the engine's git runs without: their git
    may have filtered a file the snapshot's git never would."""
    personal = {name: os.environ[name] for name in _PERSONAL_SETTINGS if name in os.environ}
    return run_git(repo_root, "config", "-z", "--get-regexp", _UNSEEDABLE_SETTINGS, env=personal)


def _can_seed(repo_root: Path) -> bool:
    """Whether a file's recorded time and size can stand for its content in this repository."""
    if os.name == "nt":  # no change time there, so an edit that puts the old time back is invisible
        return False
    found = _settings_that_forbid_seeding(repo_root)
    for setting in found.stdout.split("\0")[:-1]:
        key, given, value = setting.partition("\n")
        off = given and value.lower() in {"", "false", "warn"}  # a key alone means true
        if not off and not key.startswith("filter.lfs."):
            return False
    return found.returncode in (0, 1)


def _copy_index(repo_root: Path, tmp_index: str) -> int:
    """Copy the repository's index with its own time, in whole seconds, which git compares with
    the files' to spot an edit made in the same second. Contents and time come from one open file
    because git replaces the index by renaming a new one over it."""
    named = run_git(repo_root, "rev-parse", "--git-path", "index").stdout.removesuffix("\n")
    with (repo_root / named).open("rb") as source, open(tmp_index, "wb") as copy:
        written = os.fstat(source.fileno())
        shutil.copyfileobj(source, copy)
    os.utime(tmp_index, ns=(written.st_atime_ns, written.st_mtime_ns))
    return int(written.st_mtime)


def is_as_recorded(path: bytes, changed_at: int, modified_at: int, size: int) -> bool:
    """Whether the file is the one recorded, to the nanosecond: git compares whole seconds, which
    an edit in the same second that puts the old time back gets past. A coarse time can't say."""
    if changed_at % _COARSE_STEP_NS == 0:
        return False
    try:
        now = os.lstat(path)
    except OSError:
        return False
    return (now.st_ctime_ns, now.st_mtime_ns, now.st_size) == (changed_at, modified_at, size)


def _doubtful_entries(repo_root: Path, tmp_index: str, index_time: int) -> bytes | None:
    """The index entries whose file git must read again, or None when no entry can be trusted.

    A file that is as recorded can still differ from its blob: a filter or line-ending rule
    converted it, now or before the rule was changed.
    """
    listed = run_git_bytes(repo_root, "ls-files", "-s", "-z", "--debug", index_file=tmp_index)
    root = os.fsencode(repo_root)
    doubtful: list[bytes] = []
    recorded: list[tuple[bytes, bytes, bytes]] = []
    read_to = 0
    for entry in _INDEX_ENTRY_RE.finditer(listed.stdout):
        info, mode, blob, path, changed_s, changed_ns, modified_s, modified_ns, size, flags = (
            entry.groups()
        )
        # Flags are assume-unchanged and skip-worktree, which hide edits; other modes, submodules.
        if entry.start() != read_to or flags != b"0" or mode not in _FILE_MODES:
            return None
        read_to = entry.end()
        changed_at = int(changed_s) * 1_000_000_000 + int(changed_ns)
        modified_at = int(modified_s) * 1_000_000_000 + int(modified_ns)
        # An entry with no size has no file recorded, and asking about its blob could download it.
        if (
            size != b"0"
            and int(changed_s) < index_time
            and is_as_recorded(os.path.join(root, path), changed_at, modified_at, int(size))
        ):
            recorded.append((info, blob, size))
        else:
            doubtful.append(info)
    if read_to != len(listed.stdout):
        return None
    blob_sizes = run_git_bytes(
        repo_root,
        "cat-file",
        "--batch-check=%(objectsize)",
        "--buffer",
        stdin=b"".join(blob + b"\n" for _, blob, _ in recorded),
    ).stdout.splitlines()
    converted = run_git_bytes(
        repo_root, "ls-files", "-s", "-z", "--", *_CONVERTED_PATHS, index_file=tmp_index
    )
    if len(blob_sizes) != len(recorded) or converted.returncode != 0:
        return None
    doubtful += [
        info
        for (info, _, size), blob_size in zip(recorded, blob_sizes, strict=True)
        if size != blob_size
    ]
    return b"".join(doubtful) + converted.stdout


def seed_index(repo_root: Path, tmp_index: str) -> bool:
    """Start the temporary index at `HEAD` with the file times the repository's own index holds,
    so git reads only the files that may have changed."""
    try:
        if not _can_seed(repo_root):
            return False
        index_time = _copy_index(repo_root, tmp_index)
        if run_git(repo_root, "read-tree", "--reset", "HEAD", index_file=tmp_index).returncode != 0:
            return False
        doubtful = _doubtful_entries(repo_root, tmp_index, index_time)
        if doubtful is None:
            return False
        forgotten = run_git_bytes(
            repo_root, "update-index", "-z", "--index-info", index_file=tmp_index, stdin=doubtful
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return forgotten.returncode == 0
