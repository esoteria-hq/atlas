"""The user's command-line logins: one folder on the data disk that every command sees, where any
CLI keeps its sign-in, so `gh auth login` or `vercel login` is done once for every later task.
Why: docs/adr/2026-10-29-the-cloud-computer-may-hold-the-users-command-line-logins.md.
"""

import contextlib
import os
import re
import secrets
import stat
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from cloud_computer.files import FileRefusal

type CodingJobScope = bool | str | dict[str, Any]

FOLDER = "cli-logins"
IN_SANDBOX = Path("/cli-logins")
HOME = "home"
HARNESSES = "harnesses"
# Folders only: a file bound alone breaks every CLI that saves by renaming a new file over it.
HOME_FOLDERS = (
    ".config",
    ".local",
    ".ssh",
    ".aws",
    ".docker",
    ".kube",
    ".azure",
    ".gnupg",
    ".vercel",
    ".fly",
    ".supabase",
    ".railway",
    ".terraform.d",
    ".wrangler",
)

# A coding job sees only its agents' folders, so no login reaches it: the 2026-11-07 ADR,
# "A coding job's pushes go through the server and its pull request needs no card".
CLAUDE_CODE_FOLDER = ".local/share/atlas-claude-code"
CODEX_FOLDER = ".local/share/atlas-codex"
PI_FOLDER = ".local/share/atlas-pi"
AGENT_CODING_FOLDERS: dict[str, tuple[str, ...]] = {
    "atlas": (".local/share/opencode", ".local/state/opencode"),
    "pi": (PI_FOLDER,),
    "claude_code": (CLAUDE_CODE_FOLDER,),
    "codex": (CODEX_FOLDER,),
}
CODING_JOB_FOLDERS = (
    ".local/share/opencode",
    ".local/state/opencode",
    PI_FOLDER,
    CLAUDE_CODE_FOLDER,
    CODEX_FOLDER,
)

_HARNESS_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
_STATE_DIR_SEGMENT = re.compile(r"^[A-Za-z0-9._-]+$")
_RESERVED_HARNESS_SLUGS = frozenset({"atlas", "pi", "claude_code", "codex", "acp"})
_FORBIDDEN_STATE_ROOTS = frozenset(
    {
        *HOME_FOLDERS,
        ".claude",
        ".codex",
        ".pi",
        ".git",
        ".netrc",
        "Atlas",
        "Library",
        "coding-jobs",
        "chats",
        "routines",
        "uploads",
        "downloads",
        "earlier",
    }
) - {".config", ".local"}
_SHARED_XDG_ROOTS = frozenset({".config", ".local", ".local/share", ".local/state", ".cache"})
_FORBIDDEN_STATE_PREFIXES = (
    ".config/gh",
    ".config/git",
    ".config/glab-cli",
    ".config/gcloud",
    ".config/opencode",
    ".local/share/opencode",
    ".local/share/atlas-claude-code",
    ".local/share/atlas-codex",
    ".local/share/atlas-pi",
    ".local/share/claude",
    ".local/state/claude",
)


def validate_harness_slug(slug: str) -> str:
    """Validate an ACP harness slug and return it, raising ValueError if invalid or reserved."""
    if not _HARNESS_SLUG.fullmatch(slug) or slug in _RESERVED_HARNESS_SLUGS:
        raise ValueError(f"Invalid ACP harness id {slug!r}.")
    return slug


def validate_harness_state_dir(path: str) -> str:
    """Validate one custom ACP harness relative state folder under $HOME."""
    if not path or len(path) > 120:
        raise ValueError("Each state folder must be a short relative path under the home folder.")
    if path.startswith("/") or path.endswith("/") or "//" in path or "\\" in path:
        raise ValueError(f"State folder {path!r} must be a relative POSIX path.")
    parts = path.split("/")
    if len(parts) > 4:
        raise ValueError(f"State folder {path!r} is nested too deeply.")
    for segment in parts:
        if segment in (".", "..") or not _STATE_DIR_SEGMENT.fullmatch(segment):
            raise ValueError(f"State folder {path!r} has an invalid segment.")
        if segment.startswith(".env"):
            raise ValueError(f"State folder {path!r} can't reference .env files or folders.")
    if not parts[0].startswith("."):
        raise ValueError(f"State folder {path!r} must be a dotfolder under the home folder.")
    if parts[0] in _FORBIDDEN_STATE_ROOTS or path in _SHARED_XDG_ROOTS:
        raise ValueError(f"State folder {path!r} is protected.")
    for prefix in _FORBIDDEN_STATE_PREFIXES:
        if path == prefix or path.startswith(f"{prefix}/"):
            raise ValueError(f"State folder {path!r} is protected.")
    return path


# Linked from the home folder, not bound: a file bound alone breaks CLIs that save by renaming.
NETRC = ".netrc"
MOST_NETRC_BYTES = 1024 * 1024

CONFIG_LOCATIONS: dict[str, str] = {
    "GH_CONFIG_DIR": "gh",
    "GLAB_CONFIG_DIR": "glab-cli",
    "NPM_CONFIG_USERCONFIG": "npmrc",
}
# npm skips an empty variable, so Node's options get npm's own default rather than nothing.
FIXED_PROGRAMS: dict[str, str] = {
    "GH_PAGER": "cat",
    "GH_BROWSER": "false",
    "GH_EDITOR": "editor",
    "GLAB_PAGER": "cat",
    "GLAB_BROWSER": "false",
    # glab before 1.60 reads its browser setting's variable only by this name.
    "BROWSER": "false",
    "GLAB_EDITOR": "editor",
    "npm_config_script_shell": "/bin/sh",
    "npm_config_shell": "/bin/bash",
    "npm_config_editor": "editor",
    "npm_config_browser": "false",
    "npm_config_git": "git",
    "npm_config_node_options": "--stack-trace-limit=10",
    "npm_config_init_module": "~/.npm-init.js",
}


def folder(data: Path) -> Path:
    """The logins folder under `data`, unchecked (`opened` checks it)."""
    return data / FOLDER


def opened(data: Path) -> int:
    """A descriptor of the logins folder under `data`, made when missing, for a sandbox to bind
    (bwrap's `--bind-fd`), so the folder checked is the folder bound. A link, or a folder not this
    user's own or open to others, is refused. The caller closes the descriptor."""
    logins = folder(data)
    with contextlib.suppress(FileExistsError):
        logins.mkdir(mode=0o700)
    try:
        descriptor = os.open(logins, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        if logins.is_symlink():
            raise FileRefusal("The command-line logins folder cannot be a symbolic link.") from None
        raise _not_its_own() from None
    found = os.fstat(descriptor)
    if found.st_uid != os.geteuid() or found.st_mode & 0o077:
        os.close(descriptor)
        raise _not_its_own()
    return descriptor


def prepare_home(logins: int, home: Path | None) -> None:
    """Make the kept home folders and git's global settings in the logins folder `logins` (from
    `opened`). Given `home`, its own sign-in folders and `.gitconfig` move in once, never replacing
    a non-empty one, and only the terminal user's own."""
    kept = _folder_at(logins, HOME)
    try:
        if home is not None:
            _adopt(kept, home)
        _made(kept, (".config", "git"), ("config", "credentials"))
        _made(kept, (".local", "share"), ())
        _made(kept, (".local", "state"), ())
        for name in HOME_FOLDERS:
            os.close(_folder_at(kept, name))
    finally:
        os.close(kept)


def home_folders(logins: int) -> list[tuple[int, str]]:
    """Each of `HOME_FOLDERS` in `logins` as a descriptor and its name, opened without following a
    link. Only for a sandbox that binds them all: an unbound descriptor leads out of it. The caller
    closes each."""
    kept = _folder_at(logins, HOME)
    try:
        return [(_folder_at(kept, name), name) for name in HOME_FOLDERS]
    finally:
        os.close(kept)


def acp_harness_folders(
    logins: int, harness_id: str, state_dirs: Sequence[str]
) -> list[tuple[int, str]]:
    """Isolated folders for one custom ACP harness under `cli-logins/harnesses/<harness_id>/`,
    bound at each validated relative target path in `$HOME`. Never touches `cli-logins/home`."""
    slug = validate_harness_slug(harness_id)
    validated = [validate_harness_state_dir(each) for each in state_dirs]
    if not validated:
        return []
    root = _folder_at(logins, HARNESSES)
    found: list[tuple[int, str]] = []
    try:
        own = _folder_at(root, slug)
        try:
            for index, target in enumerate(validated):
                found.append((_folder_at(own, f"dir-{index}"), target))
        except FileRefusal:
            for fd, _ in found:
                os.close(fd)
            raise
        finally:
            os.close(own)
    finally:
        os.close(root)
    return found


def coding_job_folders(logins: int, agent: str | None = None) -> list[tuple[int, str]]:
    """Each of the coding job's folders in `logins` (scoped to `agent` when named, else all of
    `CODING_JOB_FOLDERS`), made private when missing, as a descriptor and its home folder path,
    for a coding job's sandbox alone. The caller closes each."""
    wanted = AGENT_CODING_FOLDERS.get(agent, CODING_JOB_FOLDERS) if agent else CODING_JOB_FOLDERS
    kept = _folder_at(logins, HOME)
    found: list[tuple[int, str]] = []
    try:
        for path in wanted:
            opened = [kept]
            try:
                for name in path.split("/"):
                    opened.append(_folder_at(opened[-1], name))
            except FileRefusal:
                for each in opened[1:]:
                    os.close(each)
                raise
            found.append((opened.pop(), path))
            for each in opened[1:]:
                os.close(each)
    except FileRefusal:
        for each, _ in found:
            os.close(each)
        raise
    finally:
        os.close(kept)
    return found


def _adopt(kept: int, home: Path) -> None:
    try:
        home_fd = os.open(home, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        return
    try:
        for name in HOME_FOLDERS:
            _make_room(kept, name, home_fd, name, folder=True)
            if not _there(kept, name):
                _moved(home_fd, name, kept, name, folder=True)
        config = _folder_at(kept, ".config")
        try:
            git = _folder_at(config, "git")
            try:
                _make_room(git, "config", home_fd, ".gitconfig", folder=False)
                if not _there(git, "config"):
                    _moved(home_fd, ".gitconfig", git, "config", folder=False)
            finally:
                os.close(git)
        finally:
            os.close(config)
    finally:
        os.close(home_fd)


def _make_room(kept: int, name: str, home: int, found: str, *, folder: bool) -> None:
    if _movable(home, found, folder=folder) is None or not _unused(kept, name):
        return
    if not folder:
        os.unlink(name, dir_fd=kept)
        return
    for _, folders, files, inside in os.fwalk(name, dir_fd=kept, topdown=False):
        for each in files:
            os.unlink(each, dir_fd=inside)
        for each in folders:
            os.rmdir(each, dir_fd=inside)
    os.rmdir(name, dir_fd=kept)


def _unused(parent: int, name: str) -> bool:
    try:
        top = os.stat(name, dir_fd=parent, follow_symlinks=False)
    except OSError:
        return False
    if stat.S_ISREG(top.st_mode):
        return top.st_size == 0
    if not stat.S_ISDIR(top.st_mode):
        return False
    for _, folders, files, inside in os.fwalk(name, dir_fd=parent):
        for each in (*folders, *files):
            found = os.stat(each, dir_fd=inside, follow_symlinks=False)
            if stat.S_ISLNK(found.st_mode) or (stat.S_ISREG(found.st_mode) and found.st_size):
                return False
    return True


def _there(parent: int, name: str) -> bool:
    try:
        os.stat(name, dir_fd=parent, follow_symlinks=False)
    except FileNotFoundError:
        return False
    return True


def _movable(source: int, name: str, *, folder: bool) -> os.stat_result | None:
    try:
        found = os.stat(name, dir_fd=source, follow_symlinks=False)
    except OSError:
        return None
    kind = stat.S_ISDIR if folder else stat.S_ISREG
    return found if kind(found.st_mode) and found.st_uid == os.geteuid() else None


def _moved(source: int, name: str, target: int, as_name: str, *, folder: bool) -> None:
    found = _movable(source, name, folder=folder)
    if found is None:
        return
    try:
        os.rename(name, as_name, src_dir_fd=source, dst_dir_fd=target)
    except OSError:
        return
    with contextlib.suppress(OSError):
        moved = os.stat(as_name, dir_fd=target, follow_symlinks=False)
        if (moved.st_dev, moved.st_ino) != (found.st_dev, found.st_ino):
            os.rename(as_name, name, src_dir_fd=target, dst_dir_fd=source)


def link_netrc(logins: int, home: Path, seen_at: Path) -> None:
    """Make `home`'s `.netrc` a link to the logins' own (seen by a command at `seen_at`). A `.netrc`
    file of this user's own found there is taken in first; anything else is left as it is."""
    kept = _folder_at(logins, HOME)
    try:
        _take_back(kept, home / NETRC)
        with contextlib.suppress(FileExistsError):
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
            os.close(os.open(NETRC, flags, 0o600, dir_fd=kept))
    finally:
        os.close(kept)
    target = str(seen_at / HOME / NETRC)
    link = home / NETRC
    with contextlib.suppress(OSError):
        if os.readlink(link) == target:
            return
    if link.exists(follow_symlinks=False) and not link.is_symlink():
        return
    placed = home / f".netrc.{secrets.token_hex(6)}"
    with contextlib.suppress(OSError):
        placed.symlink_to(target)
        placed.replace(link)
    with contextlib.suppress(FileNotFoundError):
        placed.unlink()


def _planted_by_another(found: os.stat_result) -> bool:
    """The browser's user may write in the home folder, so a `.netrc` there that isn't a private
    file of this user's own, with no second name, may be theirs."""
    return (
        not stat.S_ISREG(found.st_mode)
        or found.st_uid != os.geteuid()
        or found.st_nlink != 1
        or bool(stat.S_IMODE(found.st_mode) & 0o077)
    )


def _take_back(kept: int, found: Path) -> None:
    try:
        descriptor = os.open(found, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return
    try:
        facts = os.fstat(descriptor)
        if _planted_by_another(facts) or facts.st_size > MOST_NETRC_BYTES:
            return
        content = os.read(descriptor, MOST_NETRC_BYTES + 1)
    finally:
        os.close(descriptor)
    written = f".netrc.{secrets.token_hex(6)}"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    out = os.open(written, flags, 0o600, dir_fd=kept)
    try:
        os.write(out, content)
    finally:
        os.close(out)
    os.replace(written, NETRC, src_dir_fd=kept, dst_dir_fd=kept)
    with contextlib.suppress(FileNotFoundError):
        found.unlink()


def _made(kept: int, folders: tuple[str, ...], files: tuple[str, ...]) -> None:
    opened = [kept]
    try:
        for name in folders:
            opened.append(_folder_at(opened[-1], name))
        for name in files:
            with contextlib.suppress(FileExistsError):
                flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
                os.close(os.open(name, flags, 0o600, dir_fd=opened[-1]))
    finally:
        for descriptor in opened[1:]:
            os.close(descriptor)


def _folder_at(parent: int, name: str) -> int:
    with contextlib.suppress(FileExistsError):
        os.mkdir(name, 0o700, dir_fd=parent)
    try:
        return os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    except OSError:
        raise FileRefusal(f"The command-line logins' {name} isn't a folder.") from None


def _not_its_own() -> FileRefusal:
    return FileRefusal(
        "The command-line logins folder isn't the terminal's own, open to it alone, "
        "so its logins aren't used."
    )


def environment(
    logins: Path | None, *, sandboxed: bool, home: Path | None = None
) -> dict[str, str]:
    """The variables that send gh, glab and npm to their places in `logins` and fix the programs
    their settings could name, plus XDG's folders and git's settings under `home` when given; none
    without the logins (a repository transfer)."""
    if logins is None:
        return {}
    seen_at = IN_SANDBOX if sandboxed else logins
    kept = (
        {
            "XDG_CONFIG_HOME": str(home / ".config"),
            "XDG_DATA_HOME": str(home / ".local" / "share"),
            "XDG_STATE_HOME": str(home / ".local" / "state"),
            "GIT_CONFIG_GLOBAL": str(home / ".config" / "git" / "config"),
        }
        if home is not None
        else {}
    )
    return {
        **{name: str(seen_at / place) for name, place in CONFIG_LOCATIONS.items()},
        **FIXED_PROGRAMS,
        **kept,
    }
