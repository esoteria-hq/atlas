"""The user's command-line logins: one folder on the data disk that every command sees, where any
CLI keeps its sign-in, so `gh auth login` or `vercel login` is done once for every later task, as
Grok Bot's computer keeps its `cli-config`. gh, glab and npm are sent to their places by their own
variables; every other CLI keeps its sign-in where it always does, in the home folder's `.config`,
`.local` or one of the dot-folders Grok Bot keeps (`HOME_FOLDERS`), which a command's sandbox binds
from here over the home folder (`prepare_home`, `home_folders`); git's global settings and stored
credentials go in that `.config`, and the home folder's `.netrc` (the machine logins curl, git and
pip read) is a link to the logins' own (`link_netrc`). A coding job's commands see none of it but
its coding agents' own folders (`CODING_JOB_FOLDERS`, `coding_job_folders`).

The folder belongs to the terminal's user alone (cc-terminal, 0700): the browser's user can't read
it, and commands still can't read the saved sign-ins. A trusted repository transfer never sees it.
It is used only while it is still that: the browser's user owns `/data` and could swap another
folder in. Each CLI's settings live beside its login, so a command could name a program there
for every later signed-in command to run; for gh, glab and npm the variables they read before
their own settings fix those programs (pager, browser, editor, npm's script shell). For any other
CLI, Auto Review, which checks every command, is the guard, as on Grok Bot's computer.
See `docs/adr/2026-10-29-the-cloud-computer-may-hold-the-users-command-line-logins.md`.
"""

import contextlib
import os
import secrets
import stat
from pathlib import Path

from cloud_computer.files import FileRefusal

FOLDER = "cli-logins"
# Where a command's sandbox sees the folder.
IN_SANDBOX = Path("/cli-logins")
# The folder inside it holding the home folder's sign-in folders, under their own names.
HOME = "home"
# The home folder's folders where CLIs keep their sign-ins: XDG's config and data, and the
# dot-folders Grok Bot keeps in its cli-config (`box-scripts/persist-cli-auth`). Folders only: a
# file bound alone breaks every CLI that saves by writing a new file and renaming it over.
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

# The kept folders a coding job's commands see, its coding agents' own (OpenCode's sessions; the
# installs, settings and sessions of the user's Claude Code and Codex, Codex's sign-in among
# them), and nothing else of the logins: each of `HOME_FOLDERS` is an empty, throwaway folder for
# it, so no gh login, git credential or key reaches a coding agent, whose pushes go through the
# server (the ADR "A coding job's pushes go through the server", 2026-11-07).
CLAUDE_CODE_FOLDER = ".local/share/atlas-claude-code"
CODEX_FOLDER = ".local/share/atlas-codex"
CODING_JOB_FOLDERS = (
    ".local/share/opencode",
    ".local/state/opencode",
    CLAUDE_CODE_FOLDER,
    CODEX_FOLDER,
)

# The one home file kept with the logins: the machine logins curl, git, pip and Heroku's CLI read.
# A file bound alone breaks a CLI that saves by renaming over it, so the home folder's `.netrc` is
# a link to the kept one instead (`link_netrc`).
NETRC = ".netrc"
# The most of a `.netrc` taken back into the logins.
MOST_NETRC_BYTES = 1024 * 1024

# Each supported CLI's config location, by the variable the CLI itself reads it from, as a path
# inside the folder. A CLI is supported only when it can be told where its config lives.
CONFIG_LOCATIONS: dict[str, str] = {
    "GH_CONFIG_DIR": "gh",
    "GLAB_CONFIG_DIR": "glab-cli",
    "NPM_CONFIG_USERCONFIG": "npmrc",
}
# The programs a CLI's own settings could name, fixed by the variables it reads first. npm skips
# an empty variable, so Node's options get its own default rather than nothing.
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
    """Where the logins folder is under the data folder `data`, unchecked: a command run
    without a sandbox (tests) names it by this path."""
    return data / FOLDER


def opened(data: Path) -> int:
    """A descriptor of the logins folder under `data`, made when missing, for a command's
    sandbox to bind (bwrap's `--bind-fd`): the folder checked is the folder bound, even if
    another is swapped in by name. A symbolic link there (a restored disk pointing it
    elsewhere), or a folder that isn't this user's own or that anyone else may open, is refused
    rather than used. The caller closes the descriptor."""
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
    """Make the kept home folders in the logins folder `logins` (a descriptor from `opened`), and
    git's global settings and credentials files in `.config/git`, so git saves there. Given the
    home folder `home` the sandbox binds them over, a sign-in folder of `HOME_FOLDERS` or a
    `.gitconfig` the home folder already holds for real (from before the logins kept them) is
    moved into the logins first, once: one the logins hold already is never replaced unless it is
    still empty, and only the terminal's own folder or file is moved, never one another user put
    there."""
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
    """Each of `HOME_FOLDERS` in the logins folder `logins` (a descriptor from `opened`; made by
    `prepare_home`), as a descriptor and its name, for a sandbox to bind over the home folder by
    that descriptor: opened from the checked folder without following a link, so nothing swapped
    in by name is bound. Only for a sandbox that binds them all: a descriptor a command inherits
    unbound leads out of its sandbox. The caller closes each."""
    kept = _folder_at(logins, HOME)
    try:
        return [(_folder_at(kept, name), name) for name in HOME_FOLDERS]
    finally:
        os.close(kept)


def coding_job_folders(logins: int) -> list[tuple[int, str]]:
    """Each of `CODING_JOB_FOLDERS` in the logins folder `logins` (a descriptor from `opened`),
    made private when missing, as a descriptor and its path in the home folder, opened as
    `home_folders` opens its own, for a coding job's sandbox to bind and nothing else. The caller
    closes each."""
    kept = _folder_at(logins, HOME)
    found: list[tuple[int, str]] = []
    try:
        for path in CODING_JOB_FOLDERS:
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
    """Move each sign-in folder the home folder `home` holds for real, and its `.gitconfig`, into
    the kept folder `kept` where the logins hold none yet, or only an empty one an earlier command
    made before it could move them (`_unused`)."""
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
    """Remove `name` from the kept folder `kept` when it holds nothing (`_unused`) and the home
    folder `home` has its own `found` to move in its place."""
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
    """Whether `name` in `parent` holds no sign-in: an empty file, or a folder of nothing but
    empty folders and files (as `prepare_home` makes them), with no link anywhere."""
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
    """`name` in the folder `source` when it is the terminal's own folder (or regular file), not
    a link; None for anything else."""
    try:
        found = os.stat(name, dir_fd=source, follow_symlinks=False)
    except OSError:
        return None
    kind = stat.S_ISDIR if folder else stat.S_ISREG
    return found if kind(found.st_mode) and found.st_uid == os.geteuid() else None


def _moved(source: int, name: str, target: int, as_name: str, *, folder: bool) -> None:
    """Rename `name` in the folder `source` to `as_name` in `target` when it is `_movable`; one
    swapped in between the check and the move is put back."""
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
    """Make the home folder `home`'s `.netrc` a link to the logins' own (in the logins folder
    `logins`, a descriptor from `opened`, which a command sees at `seen_at`), made private when
    missing. A `.netrc` file of this user's own found there instead (a CLI renamed its new file
    over the link) is taken into the logins first, so its machine logins are kept. Anything
    else there (another user's file, a folder) is left as it is."""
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


def _take_back(kept: int, found: Path) -> None:
    """The private file `found`, this user's own, written into the kept folder `kept` as
    `.netrc`, and removed from the home folder. One that others may read or write, or that has
    another name too (a hard link), may have been put there by the browser's user, which may
    write in the home folder: it never replaces the private one."""
    try:
        descriptor = os.open(found, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return
    try:
        facts = os.fstat(descriptor)
        if (
            not stat.S_ISREG(facts.st_mode)
            or facts.st_uid != os.geteuid()
            or facts.st_nlink != 1
            or stat.S_IMODE(facts.st_mode) & 0o077
        ):
            return
        if facts.st_size > MOST_NETRC_BYTES:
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
    """The folder path `folders` under `kept`, made when missing, with empty private `files`."""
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
    """The folder `name` in the folder `parent`, made private when missing; a link is refused."""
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
    """The variables that send gh, glab and npm to their places in `logins`, as a command sees the
    folder, and fix the programs their settings could name; and, given `home` (where the command
    sees the kept home folders: the home folder its sandbox binds them over, or for a command run
    unsandboxed the logins' own), XDG's folders and git's global settings there. None for a command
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
