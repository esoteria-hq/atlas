"""Atlas's files on the cloud computer, for the engine's file tools: a text file's lines,
searching contents or names, writing a file whole, editing one by replacing its text, a new file
of any bytes uploaded a chunk at a time (never over one already there), and a delete, which moves
a file or folder into the trash.

A request naming its task folder reaches the whole home folder, by `~/…` or by a path relative to
its task folder; `downloads/…` names the downloads folder, and `work/…` the task's old work folder
when it has one. A request naming none reaches only its task's old `work/` and `downloads/`.
Every step from the folder down is opened without following a link, so no link the terminal made,
and no `..`, reaches outside the folders, even if it appears between a check and a use. A file is
written over only when the asking session has read all of it as it is now, or wrote it (Hermes's
rule). Lines longer than `LINE_CHARS` show their start and say how much more there is. A search
stops after `SEARCH_SECONDS` in all, so no pattern holds the service.
"""

import difflib
import errno
import fnmatch
import hashlib
import itertools
import os
import secrets
import stat
import time
from bisect import bisect_right
from collections.abc import Callable, Generator, Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

import regex

from cloud_computer.carry import OriginalLeft, SpecialFile, carry_at
from cloud_computer.contracts import (
    FileDeleted,
    FileLines,
    FileMatch,
    FilePatched,
    FileSearch,
    FileUploaded,
    FileWritten,
)
from cloud_computer.contracts_base import HOME, HOME_FOLDERS
from cloud_computer.file_flags import NOFOLLOW

LINE_CHARS = 2_000
READ_CHARS = 100_000
SEARCH_SECONDS = 2.0
# The largest file read or searched as text.
TEXT_BYTES = 20_000_000
MOST_HITS = 1_000
_SEARCH_CHARS = 40_000
_DIFF_CHARS = 20_000
# Folders a search passes by: packages the terminal installed, and anything hidden.
_PASSED_BY = frozenset({"node_modules", "__pycache__", "site-packages"})
_NOT_FOLLOWED = NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
# The home folder's own folders, which the service and every task rely on being there.
_KEPT = frozenset((name,) for name in HOME_FOLDERS)


class FileRefusal(Exception):
    """What was asked can't be done; the message says why in words for the model, and `status`
    is the HTTP status the service answers with."""

    status = 400


class NoSuchFile(FileRefusal):
    status = 404


class Conflict(FileRefusal):
    status = 409


@dataclass(frozen=True)
class _Path:
    """A path in one of the folders: the folder's name and the parts below it."""

    folder: str
    parts: tuple[str, ...]

    @property
    def named(self) -> str:
        return "/".join((self.folder, *self.parts)) if self.parts else f"{self.folder}/"


@dataclass
class _Seen:
    """What a session has read of a file as it was (`digest`): the line ranges it read, and
    whether a line it read was too long to show whole."""

    digest: str
    ranges: list[tuple[int, int]] = field(default_factory=list[tuple[int, int]])
    clipped: bool = False

    def covers(self, total: int) -> bool:
        if self.clipped:
            return False
        reached = 0
        for first, last in sorted(self.ranges):
            if first > reached + 1:
                return False
            reached = max(reached, last)
        return reached >= total


@dataclass(frozen=True)
class Artifact:
    name: str
    content: bytes
    digest: str


class Files:
    """The folders a task's file requests reach, and what each session has read of each file
    there: the downloads folder, the task's old work folder when it has one, and, given `home`,
    the whole home folder, where `~/…` names a file from the home folder and any other relative
    path one from the task folder `start` (`~` for the home folder itself)
    (`docs/adr/2026-10-31-one-home-folder-on-the-cloud-computer.md`)."""

    def __init__(
        self,
        downloads: Path,
        work: Path | None,
        *,
        home: Path | None = None,
        start: str = "",
    ) -> None:
        self._folders = {"downloads": downloads}
        if work is not None:
            self._folders["work"] = work
        self._start = () if start == HOME else tuple(part for part in start.split("/") if part)
        if home is not None:
            self._folders[HOME] = home
        self._seen: dict[tuple[str, str], _Seen] = {}

    def in_home(self, path: str) -> tuple[tuple[str, ...], str] | None:
        """Where `path` is in the home folder: its parts below it, the same whichever task
        names it, and its name as the model sees it; None outside the home folder."""
        home = self._folders.get(HOME)
        if home is None:
            return None
        where = self._path(path)
        full = self._folders[where.folder].joinpath(*where.parts)
        if not full.is_relative_to(home):
            return None
        return full.relative_to(home).parts, where.named

    def artifact(self, path: str, expected_digest: str | None = None) -> Artifact:
        """Pin regular-file bytes through protected descriptors; refuse a changed version."""
        where = self._path(path)
        if not where.parts:
            raise NoSuchFile(self._outside(path))
        try:
            with self._folder(where.folder, where.parts[:-1]) as folder:
                fd = os.open(
                    where.parts[-1], os.O_RDONLY | os.O_NONBLOCK | _NOT_FOLLOWED, dir_fd=folder
                )
                with os.fdopen(fd, "rb") as file:
                    before = os.fstat(file.fileno())
                    if not stat.S_ISREG(before.st_mode):
                        raise NoSuchFile(self._outside(path))
                    if before.st_size > 50_000_000:
                        raise FileRefusal("This artifact exceeds the 50 MB transfer limit.")
                    content = file.read(50_000_001)
                    after = os.fstat(file.fileno())
                    if len(content) > 50_000_000:
                        raise FileRefusal("This artifact exceeds the 50 MB transfer limit.")
                    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                        raise Conflict(
                            "The file changed while it was read; read its metadata again."
                        )
        except OSError:
            raise NoSuchFile(self._outside(path)) from None
        digest = hashlib.sha256(content).hexdigest()
        if expected_digest is not None and digest != expected_digest:
            raise Conflict(
                "The intended attachment changed; choose its current version explicitly."
            )
        return Artifact(where.parts[-1], content, digest)

    def lines(self, session_id: str, path: str, first: int, wanted: int) -> FileLines:
        """`wanted` lines of a text file from line `first` (from 1), within `READ_CHARS`; the
        session has now read those lines of it."""
        where = self._path(path)
        text = self._text(where)
        lines = _lines(text)
        shown: list[str] = []
        used = 0
        for number, line in enumerate(lines[first - 1 : first - 1 + wanted], start=first):
            line = _clipped(line)
            # As the model sees it: `N|text` and a line break.
            seen = len(str(number)) + 1 + len(line) + 1
            if shown and used + seen > READ_CHARS:
                break
            shown.append(line)
            used += seen
        if shown:
            read = lines[first - 1 : first - 1 + len(shown)]
            clipped = any(len(line) > LINE_CHARS for line in read)
            self._read(session_id, where, text, (first, first + len(shown) - 1), clipped=clipped)
        return FileLines(path=where.named, first=first, lines=shown, total_lines=len(lines))

    def search(
        self,
        path: str,
        pattern: str,
        *,
        files: bool = False,
        glob: str | None = None,
        context: int = 0,
        skip: int = 0,
        wanted: int = 50,
    ) -> FileSearch:
        """Where the regular expression `pattern` (case ignored) matches in the text files under
        `path`, with `context` lines around each; or, with `files`, the files whose name matches
        `pattern` as a glob. `glob` keeps to files named like it."""
        deadline = time.monotonic() + SEARCH_SECONDS
        found = list(self._under(self._path(path), deadline))
        if files:
            named = [each.named for each in found if _named_like(each, pattern)]
            return FileSearch(total=len(named), matches=[], files=named[skip : skip + wanted])
        compiled = _compiled(pattern)
        hits: list[tuple[_Path, list[str], int, int]] = []
        for each in found:
            if glob is not None and not _named_like(each, glob):
                continue
            if time.monotonic() > deadline:
                raise FileRefusal(_TOO_LONG)
            text = self._readable(each)
            if text is None:
                continue
            lines = _lines(text)
            hits.extend((each, lines, *place) for place in _hits(compiled, lines, deadline))
            if len(hits) >= MOST_HITS:
                break
        hits = hits[:MOST_HITS]
        counts: dict[str, int] = {}
        for each, _, _, _ in hits:
            counts[each.named] = counts.get(each.named, 0) + 1
        return FileSearch(
            total=len(hits),
            matches=_matches(hits[skip : skip + wanted], context),
            files=list(counts),
            counts=counts,
            capped=len(hits) >= MOST_HITS,
        )

    def write(
        self,
        session_id: str,
        path: str,
        content: str,
        *,
        expected_digest: str | None = None,
        admit: Callable[[int], None] | None = None,
    ) -> FileWritten:
        """Write `content` as the whole file, making its folders. A file already there is written
        over only when this session read all of it as it is now, or wrote it."""
        where = self._path(path)
        if not where.parts:
            raise FileRefusal(f"{path} is a folder: give a file's path, such as work/notes.txt.")
        try:
            with self._folder(where.folder, where.parts[:-1], make=True) as folder:
                name = where.parts[-1]
                kind = _kind(folder, name)
                if kind == "folder":
                    raise Conflict(f"{path} is a folder, not a file.")
                if kind == "link":
                    raise NoSuchFile(self._outside(path))
                if kind == "other":
                    raise Conflict(f"{path} isn't a regular file, so Atlas doesn't write over it.")
                previous_bytes = 0
                if expected_digest is not None and kind is None:
                    raise Conflict("The source version is no longer available.")
                if kind == "file":
                    text = _decoded(_read_at(folder, name, path, self._outside))
                    if text is None:
                        raise Conflict(_unread(path, text))
                    if expected_digest is not None:
                        if _digest(text) != expected_digest:
                            raise Conflict(
                                "The source version changed. Read it again before overwriting."
                            )
                    elif not self._has_read(session_id, where, text):
                        raise Conflict(_unread(path, text))
                    previous_bytes = len(text.encode())
                growth = len(content.encode()) - previous_bytes
                if admit is not None and growth > 0:
                    admit(growth)
                _replace_at(folder, name, content)
        except OSError as error:
            raise FileRefusal(f"{path} couldn't be written: {error.strerror}.") from None
        self._wrote(session_id, where, content)
        return FileWritten(path=where.named, bytes=len(content.encode()), created=kind is None)

    def patch(
        self,
        session_id: str,
        path: str,
        old: str,
        new: str,
        *,
        every: bool = False,
        admit: Callable[[int], None] | None = None,
    ) -> FilePatched:
        """Replace `old` with `new` in a text file: exactly as given, or else line for line with
        the spaces at each line's ends ignored. `old` must be there once, unless `every`."""
        if not old.strip():
            raise FileRefusal("old_string is empty: give the text to replace.")
        if old == new:
            raise FileRefusal("old_string and new_string are the same: nothing would change.")
        where = self._path(path)
        before = self._text(where)
        after, replaced = _replaced(before, old, new, every=every, path=where.named)
        growth = len(after.encode()) - len(before.encode())
        if admit is not None and growth > 0:
            admit(growth)
        try:
            with self._folder(where.folder, where.parts[:-1]) as folder:
                _replace_at(folder, where.parts[-1], after)
        except OSError as error:
            raise FileRefusal(f"{where.named} couldn't be written: {error.strerror}.") from None
        if self._has_read(session_id, where, before):
            self._wrote(session_id, where, after)
        diff = "".join(
            difflib.unified_diff(
                before.splitlines(keepends=True),
                after.splitlines(keepends=True),
                fromfile=where.named,
                tofile=where.named,
            )
        )
        if len(diff) > _DIFF_CHARS:
            diff = diff[:_DIFF_CHARS] + "\n[… the rest of the diff is left out …]"
        return FilePatched(path=where.named, replaced=replaced, diff=diff)

    def upload(
        self,
        session_id: str,
        path: str,
        data: bytes,
        offset: int,
        *,
        end: bool,
        admit: Callable[[int], None] | None = None,
    ) -> FileUploaded:
        """A chunk of a new file at `path`, kept under a hidden name until the chunk that `end`s
        it, which links it into place: refused when a file is already there, or when a chunk
        isn't the next one (`offset` must be the bytes that arrived)."""
        where = self._path(path)
        if not where.parts:
            raise FileRefusal(f"{path} is a folder: give a file's path, such as work/deck.pptx.")
        name = where.parts[-1]
        mark = hashlib.sha256(f"{session_id}/{where.named}".encode()).hexdigest()[:16]
        staged = f".atlas-upload-{mark}"
        try:
            with self._folder(where.folder, where.parts[:-1], make=True) as folder:
                if _kind(folder, name) is not None:
                    raise Conflict(f"{where.named} is already there: upload it under another name.")
                if offset == 0:
                    with suppress(FileNotFoundError):
                        os.unlink(staged, dir_fd=folder)
                    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOT_FOLLOWED
                elif _size_at(folder, staged) != offset:
                    raise Conflict(f"A piece of {where.named} went missing: upload it again.")
                else:
                    flags = os.O_WRONLY | os.O_APPEND | _NOT_FOLLOWED
                if admit is not None:
                    admit(len(data))
                fd = os.open(staged, flags, 0o660, dir_fd=folder)
                with os.fdopen(fd, "wb") as file:
                    file.write(data)
                    file.flush()
                    os.fsync(file.fileno())
                arrived = offset + len(data)
                if end:
                    try:
                        os.link(staged, name, src_dir_fd=folder, dst_dir_fd=folder)
                    except FileExistsError:
                        raise Conflict(
                            f"{where.named} is already there: upload it under another name."
                        ) from None
                    finally:
                        with suppress(FileNotFoundError):
                            os.unlink(staged, dir_fd=folder)
        except OSError as error:
            raise FileRefusal(f"{where.named} couldn't be written: {error.strerror}.") from None
        return FileUploaded(path=where.named, bytes=arrived, done=end)

    def delete(self, path: str, trash: Path) -> FileDeleted:
        """Move the file or folder at `path` into a new entry in `trash`, below its folder's
        name and its path there (`home/chats/…`), so it can be put back."""
        where = self._path(path)
        if not where.parts or (where.folder == HOME and where.parts in _KEPT):
            raise FileRefusal(f"{where.named} is one of Atlas's own folders and isn't deleted.")
        label = "home" if where.folder == HOME else where.folder
        try:
            with self._folder(where.folder, where.parts[:-1]) as folder:
                name = where.parts[-1]
                kind = _kind(folder, name)
                if kind is None:
                    raise NoSuchFile(f"There is nothing at {where.named} on the cloud computer.")
                if kind == "link":
                    raise NoSuchFile(self._outside(path))
                entry = trash / secrets.token_hex(8)
                below = entry.joinpath(*label.split("/"), *where.parts[:-1])
                below.mkdir(parents=True, mode=0o700)
                target = os.open(below, os.O_RDONLY | os.O_DIRECTORY | _NOT_FOLLOWED)
                try:
                    os.rename(name, name, src_dir_fd=folder, dst_dir_fd=target)
                except OSError as error:
                    if error.errno != errno.EXDEV:
                        raise
                    carry_at(folder, name, target)
                finally:
                    os.close(target)
        except SpecialFile as special:
            raise FileRefusal(
                f"{where.named} holds a pipe or socket ({special}) that can't be moved to the"
                " trash on another disk, so nothing was deleted."
            ) from None
        except OriginalLeft as left:
            stayed = PurePosixPath(where.named).parent / left.path
            raise FileRefusal(
                f"{where.named} was moved to the trash, but {stayed} couldn't be removed from"
                f" where it was ({left.reason}), so a second copy of it is still there."
            ) from None
        except OSError as error:
            raise FileRefusal(f"{where.named} couldn't be deleted: {error.strerror}.") from None
        return FileDeleted(path=where.named)

    def _read(
        self, session_id: str, where: _Path, text: str, lines: tuple[int, int], *, clipped: bool
    ) -> None:
        seen = self._seen.get((session_id, where.named))
        if seen is None or seen.digest != _digest(text):
            seen = self._seen[(session_id, where.named)] = _Seen(_digest(text))
        seen.ranges.append(lines)
        seen.clipped = seen.clipped or clipped

    def _wrote(self, session_id: str, where: _Path, text: str) -> None:
        self._seen[(session_id, where.named)] = _Seen(_digest(text), [(1, len(_lines(text)))])

    def _has_read(self, session_id: str, where: _Path, text: str) -> bool:
        seen = self._seen.get((session_id, where.named))
        return seen is not None and seen.digest == _digest(text) and seen.covers(len(_lines(text)))

    def _path(self, path: str) -> _Path:
        """`path` in a folder, by the model's name or the full path; with a home folder, any
        other relative path is in the task folder. Refused otherwise."""
        plain = path.removeprefix("./")
        for name, folder in self._folders.items():
            for prefix in (name, str(folder), str(folder.resolve())):
                if plain == prefix or plain.startswith(f"{prefix}/"):
                    return self._below(path, name, (), plain[len(prefix) :])
        if HOME in self._folders and not plain.startswith("/"):
            return self._below(path, HOME, self._start, plain)
        raise NoSuchFile(self._outside(path))

    def _outside(self, path: str) -> str:
        if HOME in self._folders:
            return f"{path} isn't in the cloud computer's home folder."
        return f"{path} isn't in the cloud computer's work or downloads folder."

    def _below(self, path: str, folder: str, start: tuple[str, ...], rest: str) -> _Path:
        parts = tuple(p for p in rest.split("/") if p not in ("", "."))
        if ".." in parts:
            raise NoSuchFile(self._outside(path))
        return _Path(folder, (*start, *parts))

    @contextmanager
    def _folder(self, name: str, parts: tuple[str, ...], *, make: bool = False) -> Generator[int]:
        """The folder `parts` below `name`, opened step by step without following a link."""
        refused = NoSuchFile(self._outside("/".join((name, *parts))))
        with opened_folder(self._folders[name], parts, refused, make=make) as fd:
            yield fd

    def _text(self, where: _Path) -> str:
        text = self._readable(where, refuse=True)
        if text is None:
            raise FileRefusal(
                f"{where.named} isn't a text file Atlas can read. Work with it in the terminal,"
                " or turn it into text there first."
            )
        return text

    def _readable(self, where: _Path, *, refuse: bool = False) -> str | None:
        """The file's text; None when it isn't text or is too big (NoSuchFile with `refuse`
        when there is no such file)."""
        if not where.parts:
            raise NoSuchFile(f"{where.named} is a folder, not a file.")
        try:
            with self._folder(where.folder, where.parts[:-1]) as folder:
                return _decoded(_read_at(folder, where.parts[-1], where.named, self._outside))
        except NoSuchFile:
            if refuse:
                raise
            return None
        except OSError as error:
            if refuse:
                raise FileRefusal(f"{where.named} can't be read: {error.strerror}.") from None
            return None

    def _under(self, start: _Path, deadline: float) -> Iterator[_Path]:
        """The regular files at or below `start`, by name: every folder opened without following a
        link (the start's too), hidden and package folders passed by, within `deadline`."""
        if start.parts:
            with self._folder(start.folder, start.parts[:-1]) as parent:
                kind = _kind(parent, start.parts[-1])
            if kind == "file":
                yield start
                return
            if kind == "link":
                raise NoSuchFile(self._outside(start.named))
            if kind != "folder":
                raise NoSuchFile(f"There is nothing at {start.named} on the cloud computer.")
        with self._folder(start.folder, start.parts) as top:
            for folder, dirs, names, folder_fd in os.fwalk(".", dir_fd=top, follow_symlinks=False):
                if time.monotonic() > deadline:
                    raise FileRefusal(_TOO_LONG)
                dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in _PASSED_BY)
                below = tuple(part for part in Path(folder).parts if part != ".")
                for name in sorted(names):
                    if not name.startswith(".") and _kind(folder_fd, name) == "file":
                        yield _Path(start.folder, (*start.parts, *below, name))


_TOO_LONG = (
    "The search took too long and was stopped: make the pattern simpler or more exact, or search"
    " fewer files."
)


def _unread(path: str, text: str | None) -> str:
    """Why a file already there isn't written over, and what to do instead."""
    if text is not None and any(len(line) > LINE_CHARS for line in _lines(text)):
        return (
            f"{path} is already there, and has lines longer than Read shows, so Atlas can't"
            " have read all of it: edit it with patch, or replace it in the terminal."
        )
    return (
        f"{path} is already there, and Atlas never replaces a file it hasn't read all of as it is"
        " now: read it with Read first, or edit part of it with patch."
    )


def _kind(folder: int, name: str) -> str | None:
    """What is at `name` in `folder`, its link not followed: a (regular) file, a folder, a link,
    something other (a pipe, a device), or None."""
    try:
        mode = os.stat(name, dir_fd=folder, follow_symlinks=False).st_mode
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(mode):
        return "link"
    if stat.S_ISDIR(mode):
        return "folder"
    return "file" if stat.S_ISREG(mode) else "other"


def _read_at(folder: int, name: str, path: str, outside: Callable[[str], str]) -> bytes | None:
    """The bytes of the file `name` in `folder`, its link not followed; None when too big."""
    try:
        fd = os.open(name, os.O_RDONLY | os.O_NONBLOCK | _NOT_FOLLOWED, dir_fd=folder)
    except FileNotFoundError:
        raise NoSuchFile(f"There is no file at {path} on the cloud computer.") from None
    except OSError as error:
        if error.errno in (errno.ELOOP, errno.EMLINK):
            raise NoSuchFile(outside(path)) from None
        raise
    with os.fdopen(fd, "rb") as file:
        details = os.fstat(file.fileno())
        if stat.S_ISDIR(details.st_mode):
            raise NoSuchFile(f"{path} is a folder, not a file.")
        if not stat.S_ISREG(details.st_mode):
            raise NoSuchFile(f"{path} isn't a regular file Atlas can read.")
        if details.st_size > TEXT_BYTES:
            return None
        return file.read()


def _size_at(folder: int, name: str) -> int | None:
    """The size of the regular file `name` in `folder`, its link not followed; None otherwise."""
    try:
        details = os.stat(name, dir_fd=folder, follow_symlinks=False)
    except FileNotFoundError:
        return None
    return details.st_size if stat.S_ISREG(details.st_mode) else None


def _decoded(data: bytes | None) -> str | None:
    if data is None or b"\x00" in data[:8_192]:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _replace_at(folder: int, name: str, content: str) -> None:
    """Write `content` as `name` in `folder` all at once, through a new file nobody could have
    made first (a random name, opened only if it doesn't exist), renamed over it."""
    staged = f".atlas-{secrets.token_hex(8)}"
    fd = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOT_FOLLOWED, 0o660, dir_fd=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        os.replace(staged, name, src_dir_fd=folder, dst_dir_fd=folder)
    except BaseException:
        with suppress(FileNotFoundError):
            os.unlink(staged, dir_fd=folder)
        raise


@contextmanager
def opened_folder(
    root: Path, parts: tuple[str, ...], refused: Exception, *, make: bool = False
) -> Generator[int]:
    """The folder `parts` below `root`, opened step by step without following a link, each step
    made first when `make`; `refused` raised when a step is missing or a link."""
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | _NOT_FOLLOWED)
    try:
        for part in parts:
            if make:
                with suppress(FileExistsError):
                    os.mkdir(part, 0o770, dir_fd=fd)
            try:
                child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | _NOT_FOLLOWED, dir_fd=fd)
            except OSError:
                raise refused from None
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def _lines(text: str) -> list[str]:
    """The text's lines; a last line break ends the last line rather than starting another."""
    lines = text.split("\n")
    if text.endswith("\n"):
        lines.pop()
    return lines


def _replaced(text: str, old: str, new: str, *, every: bool, path: str) -> tuple[str, int]:
    found = text.count(old)
    if found == 1 or (found > 1 and every):
        return text.replace(old, new), found
    if found > 1:
        raise Conflict(_ambiguous(path, text, old, found))
    wanted = [line.strip() for line in old.strip("\n").split("\n")]
    starts = _trimmed_matches(text, wanted)
    if len(starts) > 1 and not every:
        raise Conflict(
            f"old_string is in {path} {len(starts)} times: give more of the text around it, or"
            " set replace_all."
        )
    if not starts:
        raise NoSuchFile(
            f"old_string isn't in {path}: read it with Read and copy the text exactly."
        )
    lines = text.split("\n")
    instead = new.strip("\n").split("\n") if new.strip("\n") else []
    for start in reversed(starts):
        lines[start : start + len(wanted)] = instead
    return "\n".join(lines), len(starts)


def _trimmed_matches(text: str, wanted: list[str]) -> list[int]:
    """Where `wanted`'s lines are, line for line with the spaces at each line's ends ignored,
    none overlapping the one before."""
    lines = [line.strip() for line in text.split("\n")]
    starts: list[int] = []
    for start in range(len(lines) - len(wanted) + 1):
        overlaps = bool(starts) and start < starts[-1] + len(wanted)
        if not overlaps and lines[start : start + len(wanted)] == wanted:
            starts.append(start)
    return starts


def _ambiguous(path: str, text: str, old: str, found: int) -> str:
    at, lines = 0, list[str]()
    for _ in range(min(found, 5)):
        at = text.index(old, at)
        lines.append(str(text.count("\n", 0, at) + 1))
        at += len(old)
    return (
        f"old_string is in {path} {found} times (lines {', '.join(lines)}): give more of the text"
        " around it, or set replace_all."
    )


def _compiled(pattern: str) -> regex.Pattern[str]:
    try:
        return regex.compile(pattern, regex.IGNORECASE | regex.MULTILINE)
    except regex.error as error:
        raise FileRefusal(f"That pattern isn't a valid regular expression: {error}.") from None


def _hits(pattern: regex.Pattern[str], lines: list[str], deadline: float) -> list[tuple[int, int]]:
    """Each place `pattern` matches in the text of `lines`, as its first and last line (from 1),
    within `deadline`."""
    starts = [0, *itertools.accumulate(len(line) + 1 for line in lines[:-1])]
    hits: list[tuple[int, int]] = []
    try:
        left = max(0.01, deadline - time.monotonic())
        for match in pattern.finditer("\n".join(lines), timeout=left):
            first = bisect_right(starts, match.start())
            last = bisect_right(starts, max(match.start(), match.end() - 1))
            if hits and hits[-1][1] >= first:
                hits[-1] = (hits[-1][0], max(hits[-1][1], last))
            else:
                hits.append((first, last))
            if len(hits) >= MOST_HITS:
                break
    except TimeoutError:
        raise FileRefusal(_TOO_LONG) from None
    return hits


def _matches(hits: list[tuple[_Path, list[str], int, int]], context: int) -> list[FileMatch]:
    matches: list[FileMatch] = []
    used = 0
    for where, lines, first, last in hits:
        shown = "\n".join(
            f"{number}{':' if first <= number <= last else '-'}{_clipped(lines[number - 1])}"
            for number in range(max(1, first - context), min(len(lines), last + context) + 1)
        )
        if matches and used + len(shown) > _SEARCH_CHARS:
            break
        matches.append(FileMatch(path=where.named, line=first, lines=shown))
        used += len(shown)
    return matches


def _named_like(where: _Path, glob: str) -> bool:
    return bool(where.parts) and fnmatch.fnmatch(where.parts[-1].lower(), glob.lower())


def _clipped(line: str) -> str:
    if len(line) <= LINE_CHARS:
        return line
    return f"{line[:LINE_CHARS]} … [{len(line) - LINE_CHARS:,} more characters on this line]"


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()
