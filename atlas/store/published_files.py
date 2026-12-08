"""Immutable published file versions owned by a Profile rather than a session, and the one
spelling of the cloud computer path each was published from."""

import hashlib
import mimetypes
import os
import re
import shutil
import sqlite3
import stat
import uuid
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any, Literal

from atlas import config, file_kinds, no_follow, paths
from atlas.home_paths import OLD_TASK_FOLDER, as_shown, shown
from atlas.store import document_sources, sessions
from atlas.store.db import transaction

type Kind = Literal["pdf", "office", "text", "markdown", "image", "video", "canvas", "doc", "other"]

CANVAS = ".canvas.tsx"
DOC = ".doc.md"


def is_canvas(name: str) -> bool:
    return name.lower().endswith(CANVAS)


def title_of(name: str) -> str:
    """A file's name as a title: `Pipeline check.md` is `Pipeline check`, a Doc's `Plan.doc.md`
    is `Plan` and a Canvas's `Pipeline.canvas.tsx` is `Pipeline`."""
    for ending in (DOC, CANVAS):
        if name.lower().endswith(ending):
            return name[: -len(ending)] or name
    return Path(name).stem or name


FULL_PATH = re.compile(r"^/((?:work|downloads|projects)/.+)$")


def normal_path(path: str, *, folder: str | None = None) -> str:
    """A cloud computer path in the one spelling a published file records (`~/…`, or an old
    task's `work/…` and `downloads/…`); given the task's `folder` in the home folder, a path
    relative to it from `~/` on."""
    spelled = as_shown(re.sub(r"/{2,}", "/", path.strip()))
    while spelled.startswith("./"):
        spelled = spelled[2:]
    spelled = spelled.rstrip("/")
    full = FULL_PATH.match(OLD_TASK_FOLDER.sub("/", spelled, count=1))
    if full:
        return full.group(1)
    if (
        folder is None
        or spelled in ("", "~")
        or spelled.startswith(("/", "~/", "work/", "downloads/"))
    ):
        return spelled
    return f"{shown(folder)}/{spelled}"


@dataclass(frozen=True)
class PublishedFile:
    id: str
    task_id: str
    session_id: str
    reply_id: int | None
    name: str
    kind: Kind
    media_type: str
    size: int
    digest: str
    created_at: float
    source_path: str | None = None
    copy_of: str | None = None
    pdf_copy_id: str | None = None


_COLUMNS = (
    "f.*, (SELECT c.id FROM published_files c WHERE c.copy_of=f.id AND c.kind='pdf' "
    "ORDER BY c.created_at DESC LIMIT 1)"
)
_SELECT = f"SELECT {_COLUMNS} FROM published_files f"
_FIELDS = len(fields(PublishedFile))
_MOST_MADE = 500
_ROOT_WORK = (
    "WITH RECURSIVE up(file_id,id,parent_id,session_id) AS ("
    "SELECT f.id,f.task_id,t.parent_id,f.session_id FROM published_files f "
    "LEFT JOIN tasks t ON t.id=f.task_id WHERE f.copy_of IS NULL AND (? IS NULL OR f.id=?) "
    "UNION ALL SELECT up.file_id,t.id,t.parent_id,t.session_id FROM up "
    "JOIN tasks t ON t.id=up.parent_id), "
    "work(file_id,session_id) AS (SELECT up.file_id,COALESCE((SELECT card.session_id "
    "FROM execution_followups e JOIN execution_cards c ON c.task_id=e.execution_id "
    "JOIN tasks card ON card.id=c.task_id WHERE e.task_id=up.id "
    "AND c.discussion_session_id=up.session_id),up.session_id) FROM up "
    "WHERE up.parent_id IS NULL OR NOT EXISTS (SELECT 1 FROM tasks p WHERE p.id=up.parent_id)) "
)


def find(database: sqlite3.Connection, file_id: str) -> PublishedFile | None:
    row = database.execute(f"{_SELECT} WHERE f.id=?", (file_id,)).fetchone()
    return PublishedFile(*row) if row else None


def newest_from(
    database: sqlite3.Connection, session_id: str, source_path: str
) -> PublishedFile | None:
    """The newest file the session's work published from the cloud computer file `source_path`."""
    row = database.execute(
        f"{_SELECT} WHERE f.session_id=? AND f.source_path=? AND f.copy_of IS NULL "
        "ORDER BY f.created_at DESC, f.rowid DESC LIMIT 1",
        (session_id, source_path),
    ).fetchone()
    return PublishedFile(*row) if row else None


def list_files(
    database: sqlite3.Connection, session_id: str | None = None, reply_id: int | None = None
) -> list[PublishedFile]:
    """The files shown to the user, newest first; PDF copies come only as their file's
    `pdf_copy_id`."""
    rows = database.execute(
        f"{_SELECT} WHERE f.copy_of IS NULL AND (? IS NULL OR f.session_id=?) "
        "AND (? IS NULL OR f.reply_id=?) ORDER BY f.created_at DESC,f.id",
        (session_id, session_id, reply_id, reply_id),
    )
    return [PublishedFile(*row) for row in rows]


def root_sessions(database: sqlite3.Connection, file_id: str | None = None) -> dict[str, str]:
    """Each file's root session, every file's or just `file_id`'s: the session of the task at the
    top of the Subagents it was made under; a discussion of a card is its own root."""
    rows = database.execute(
        _ROOT_WORK + "SELECT file_id,session_id FROM up WHERE parent_id IS NULL "
        "OR NOT EXISTS (SELECT 1 FROM tasks p WHERE p.id=up.parent_id)",
        (file_id, file_id),
    )
    return {str(row[0]): str(row[1]) for row in rows}


@dataclass(frozen=True)
class Made:
    file: PublishedFile
    made_in: str
    publication_order: int
    routine_id: str | None = None
    run_task_id: str | None = None
    session_id: str | None = None


def delivered(database: sqlite3.Connection) -> dict[str, float | None]:
    """The files that reached the user, each with when it was sent (None for one a background
    run's result linked); a deck's storyboard is never one."""
    linked: dict[str, float | None] = {
        str(row[0]): None
        for row in database.execute(
            "SELECT j.value FROM execution_cards c, json_each(c.communication_refs,'$.files') j"
        )
    }
    sent = {str(row[0]): float(row[1]) for row in database.execute("SELECT * FROM sent_files")}
    plans = document_sources.storyboards(database)
    return {file_id: at for file_id, at in (linked | sent).items() if file_id not in plans}


def made_in_chats(
    database: sqlite3.Connection, file_id: str | None = None, *, delivered_only: bool = False
) -> list[Made]:
    """The files Atlas made in the user's chats, newest first: only the newest of a name in one
    chat, never a PDF copy, or just `file_id` when given; with `delivered_only`, only the files
    that reached the user. Which kinds are documents is the caller's."""
    rows = database.execute(
        _ROOT_WORK + f"SELECT {_COLUMNS}, COALESCE(sessions.title, ''), sessions.id, f.rowid "
        "FROM work w JOIN published_files f ON f.id=w.file_id "
        f"JOIN sessions ON sessions.id=w.session_id WHERE {sessions.REPS_CHAT} "
        "ORDER BY f.created_at DESC,f.rowid DESC LIMIT ?",
        (file_id, file_id, _MOST_MADE),
    ).fetchall()
    reached = delivered(database) if delivered_only else None
    return _newest_of_a_name(
        [
            (
                row[_FIELDS + 1],
                Made(
                    file,
                    str(row[_FIELDS]),
                    int(row[_FIELDS + 2]),
                    session_id=str(row[_FIELDS + 1]),
                ),
            )
            for row in rows
            if (file := PublishedFile(*row[:_FIELDS]))
            and (
                reached is None
                or file.id in reached
                or (file.kind in ("doc", "canvas") and file.session_id == row[_FIELDS + 1])
            )
        ]
    )


def made_by_routines(
    database: sqlite3.Connection,
    file_id: str | None = None,
    *,
    placed_only: bool = False,
    delivered_only: bool = False,
) -> list[Made]:
    """The files the user's routines' runs made, newest first: only the newest of a name from one
    routine, never a PDF copy or a brief's run, or just `file_id` when given. With `placed_only`,
    the newest version placed in Drive; with `delivered_only`, only the files that reached the
    user."""
    rows = database.execute(
        _ROOT_WORK + f"SELECT {_COLUMNS}, r.name, r.id, rr.task_id, f.rowid, w.session_id "
        "FROM work w JOIN published_files f ON f.id=w.file_id "
        "JOIN tasks t ON t.session_id=w.session_id JOIN routine_runs rr ON rr.task_id=t.id "
        "JOIN routines r ON r.id=rr.routine_id WHERE r.id NOT LIKE 'brief:%' "
        "AND (?=0 OR EXISTS (SELECT 1 FROM drive_files d WHERE d.published_file_id=f.id)) "
        "ORDER BY f.created_at DESC,f.rowid DESC LIMIT ?",
        (file_id, file_id, placed_only, _MOST_MADE),
    ).fetchall()
    rows = _reached(database, rows) if delivered_only else rows
    return _newest_of_a_name(
        [
            (
                row[_FIELDS + 1],
                Made(
                    PublishedFile(*row[:_FIELDS]),
                    str(row[_FIELDS]),
                    int(row[_FIELDS + 3]),
                    routine_id=str(row[_FIELDS + 1]),
                    run_task_id=str(row[_FIELDS + 2]),
                    session_id=str(row[_FIELDS + 4]),
                ),
            )
            for row in rows
        ]
    )


def files_from_runs(
    database: sqlite3.Connection, task_ids: list[str]
) -> list[tuple[str, PublishedFile]]:
    """Original publications by the runs and their subagents, paired with the run's task id."""
    if not task_ids:
        return []
    marks = ",".join("?" * len(task_ids))
    rows = database.execute(
        "WITH RECURSIVE run_work(run_id,task_id,session_id) AS ("
        "SELECT t.id,t.id,t.session_id FROM tasks t JOIN routine_runs rr ON rr.task_id=t.id "
        f"WHERE t.id IN ({marks}) AND rr.routine_id NOT LIKE 'brief:%' "
        "UNION ALL SELECT w.run_id,t.id,t.session_id FROM run_work w JOIN tasks t "
        "ON t.parent_id=w.task_id) "
        f"SELECT w.run_id,{_COLUMNS} FROM run_work w CROSS JOIN published_files f "
        "ON f.session_id=w.session_id AND f.task_id=w.task_id WHERE f.copy_of IS NULL "
        "ORDER BY f.created_at DESC,f.rowid DESC",
        task_ids,
    )
    return [(str(row[0]), PublishedFile(*row[1:])) for row in rows]


def made_by_atlas(
    database: sqlite3.Connection, file_id: str | None = None, *, delivered_only: bool = False
) -> list[Made]:
    """The files work Atlas started on its own made, newest first: only the newest of a name from
    one piece of work, never a PDF copy, or just `file_id` when given; with `delivered_only`, only
    the files that reached the user."""
    rows = database.execute(
        _ROOT_WORK + f"SELECT {_COLUMNS}, c.title, c.task_id, f.rowid, w.session_id "
        "FROM work w JOIN published_files f ON f.id=w.file_id "
        "JOIN tasks t ON t.session_id=w.session_id "
        "JOIN execution_cards c ON c.task_id=t.id AND c.routine_id IS NULL "
        "JOIN sessions ON sessions.id=w.session_id "
        f"WHERE NOT ({sessions.REPS_CHAT}) ORDER BY f.created_at DESC,f.rowid DESC LIMIT ?",
        (file_id, file_id, _MOST_MADE),
    ).fetchall()
    rows = _reached(database, rows) if delivered_only else rows
    return _newest_of_a_name(
        [
            (
                str(row[_FIELDS + 1]),
                Made(
                    PublishedFile(*row[:_FIELDS]),
                    str(row[_FIELDS]),
                    int(row[_FIELDS + 2]),
                    run_task_id=str(row[_FIELDS + 1]),
                    session_id=str(row[_FIELDS + 3]),
                ),
            )
            for row in rows
        ]
    )


def _reached(database: sqlite3.Connection, rows: list[Any]) -> list[Any]:
    reached = delivered(database)
    return [row for row in rows if row[0] in reached]


def _newest_of_a_name(placed: list[tuple[str, Made]]) -> list[Made]:
    seen: set[tuple[str, str]] = set()
    kept: list[Made] = []
    for place, made in placed:
        if (place, made.file.name) not in seen:
            seen.add((place, made.file.name))
            kept.append(made)
    return kept


def used_bytes() -> int:
    root = paths.published_dir()
    if not root.exists():
        return 0
    return sum(p.stat().st_size for p in root.iterdir() if p.is_file() and not p.is_symlink())


def publish(
    database: sqlite3.Connection,
    *,
    task_id: str,
    session_id: str,
    name: str,
    content: bytes,
    digest: str,
    now: float,
    source_path: str | None = None,
    copy_of: str | None = None,
    doc: bool = False,
    on_a_reply: bool = True,
) -> PublishedFile:
    """Atomically admit a version whose bytes never change, except a Doc's (`rewrite_doc`). The
    same task publishing the same name and bytes from the same place again gets the version it
    already has. It is shown on the task's reply unless `on_a_reply` is False."""
    policy = config.cloud_capabilities()
    actual = hashlib.sha256(content).hexdigest()
    if actual != digest:
        raise ValueError("This file changed while Atlas was publishing it. Read it again.")
    if len(content) > policy.file_bytes:
        raise ValueError("This file is too big to publish.")
    if not name or Path(name).name != name or name in {".", ".."}:
        raise ValueError("Choose a regular file with a safe name.")
    root = paths.published_dir()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    file_id = uuid.uuid4().hex
    suffix = Path(name).suffix.lower()
    kind: Kind = "doc" if doc else "canvas" if is_canvas(name) else file_kind(suffix)
    media_type = mimetypes.guess_type(name)[0] or "application/octet-stream"
    with transaction(database):
        previous = database.execute(
            "SELECT id FROM published_files WHERE task_id=? AND name=? AND digest=? "
            "AND copy_of IS ? AND source_path IS ?",
            (task_id, name, actual, copy_of, source_path),
        ).fetchone()
        if previous:
            found = find(database, previous[0])
            assert found is not None
            return found
        if shutil.disk_usage(root).free - len(content) < policy.free_bytes:
            raise ValueError("Published storage is at its free-space reserve. Saved files remain.")
        if used_bytes() + len(content) > policy.published_bytes:
            raise ValueError("Published file storage is full. Remove files or increase its limit.")
        reply = database.execute(
            "SELECT MIN(id) FROM messages WHERE session_id=? AND role='assistant' "
            "AND id>(SELECT message_id FROM tasks WHERE id=?) AND ?",
            (session_id, task_id, on_a_reply),
        ).fetchone()
        target = root / file_id
        temporary = root / (file_id + ".partial")
        try:
            with temporary.open("xb") as stream:
                os.chmod(temporary, 0o600)
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, target)
            database.execute(
                "INSERT INTO published_files VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    file_id,
                    task_id,
                    session_id,
                    reply[0] if reply else None,
                    name,
                    kind,
                    media_type,
                    len(content),
                    actual,
                    now,
                    source_path,
                    copy_of,
                ),
            )
        except BaseException:
            temporary.unlink(missing_ok=True)
            target.unlink(missing_ok=True)
            raise
    result = find(database, file_id)
    assert result is not None
    return result


def file_kind(suffix: str) -> Kind:
    if suffix == ".pdf":
        return "pdf"
    if suffix in {".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".odt", ".ods", ".odp"}:
        return "office"
    if suffix in {".md", ".markdown"}:
        return "markdown"
    if suffix in {".png", ".jpg", ".jpeg", ".webp", ".gif"}:
        return "image"
    if suffix in {".mp4", ".webm"}:
        return "video"
    if suffix in _TEXT:
        return "text"
    return "other"


_TEXT = {
    *(".txt", ".csv", ".tsv", ".log", ".svg"),
    *file_kinds.DATA,
    *file_kinds.WEB_PAGES,
    *file_kinds.CODE,
    *file_kinds.NOTEBOOKS,
    *file_kinds.EMAIL_FILES,
}


def read(database: sqlite3.Connection, file_id: str, offset: int, limit: int) -> tuple[bytes, bool]:
    """Read a bounded chunk without consulting or waking the cloud computer."""
    file = find(database, file_id)
    if file is None:
        raise ValueError("This published file is no longer kept.")
    if offset > file.size:
        raise ValueError("This file offset is outside the published file.")
    descriptor = no_follow.open_file(paths.published_dir() / file.id, os.O_RDONLY)
    with os.fdopen(descriptor, "rb") as stream:
        found = os.fstat(stream.fileno())
        if not stat.S_ISREG(found.st_mode) or found.st_size != file.size:
            raise ValueError("This published file is unavailable or changed.")
        stream.seek(offset)
        content = stream.read(min(limit, 1_048_576))
    return content, offset + len(content) >= file.size


def whole(database: sqlite3.Connection, file: PublishedFile) -> bytes:
    """A kept file's bytes, read a chunk at a time. Raises ValueError and OSError."""
    return b"".join(
        read(database, file.id, offset, 1_048_576)[0] for offset in range(0, file.size, 1_048_576)
    )


def earlier_versions(database: sqlite3.Connection, file: PublishedFile) -> list[PublishedFile]:
    """The files `file`'s task published before it under the same name, newest first."""
    rows = database.execute(
        f"{_SELECT} WHERE f.task_id=? AND f.name=? AND f.id<>? AND f.copy_of IS NULL "
        "AND f.created_at<=? ORDER BY f.created_at DESC,f.rowid DESC",
        (file.task_id, file.name, file.id, file.created_at),
    )
    return [PublishedFile(*row) for row in rows]


def rewrite_doc(database: sqlite3.Connection, file_id: str, content: bytes) -> None:
    """A Doc's file takes the Doc as it is now; its rendered previews go with the old bytes.
    Anything but a Doc's file is left as it is."""
    file = find(database, file_id)
    digest = hashlib.sha256(content).hexdigest()
    if file is None or file.kind != "doc" or file.digest == digest:
        return
    root = paths.published_dir()
    temporary = root / (file_id + ".partial")
    try:
        with temporary.open("xb") as stream:
            os.chmod(temporary, 0o600)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        with transaction(database):
            database.execute(
                "UPDATE published_files SET size=?, digest=? WHERE id=?",
                (len(content), digest, file_id),
            )
            os.replace(temporary, root / file_id)
    finally:
        temporary.unlink(missing_ok=True)
    (root / (file_id + ".pdf")).unlink(missing_ok=True)
    for preview in root.glob(file_id + ".*.pdf"):
        preview.unlink(missing_ok=True)


def hand_over(
    database: sqlite3.Connection, file_id: str, *, task_id: str, session_id: str
) -> PublishedFile:
    """Hand the file a helper made to the task that delivers it (`task_id` in `session_id`), shown
    in the reply being written now; a file already in that session stays as it is."""
    with transaction(database):
        file = find(database, file_id)
        if file is None:
            raise ValueError("No file Atlas made has that id.")
        if file.session_id == session_id:
            return file
        reply = database.execute(
            "SELECT MIN(id) FROM messages WHERE session_id=? AND role='assistant' AND id>"
            "(SELECT COALESCE(MAX(id), 0) FROM messages WHERE session_id=? AND role='user')",
            (session_id, session_id),
        ).fetchone()
        database.execute(
            "UPDATE published_files SET task_id=?, session_id=?, reply_id=? WHERE id=?",
            (task_id, session_id, reply[0] if reply else None, file_id),
        )
    handed = find(database, file_id)
    assert handed is not None
    return handed


def made_by_a_helper(database: sqlite3.Connection, file: PublishedFile) -> bool:
    """Whether `file` is still a helper's working file, which the user sees only once the parent
    hands it over."""
    row = database.execute("SELECT toolset FROM tasks WHERE id=?", (file.task_id,)).fetchone()
    return bool(row) and row[0] == "child"


def mark_sent(database: sqlite3.Connection, file_ids: list[str], now: float) -> None:
    """Record that a chat sent the user each of `file_ids`; sending one again keeps its first
    time."""
    with transaction(database):
        database.executemany(
            "INSERT OR IGNORE INTO sent_files (file_id, sent_at) VALUES (?, ?)",
            [(file_id, now) for file_id in file_ids],
        )


def finished(database: sqlite3.Connection, files: list[PublishedFile]) -> list[PublishedFile]:
    """`files` (newest first) without the working copies made on the way to a finished one: where
    a task sent the user any of its files, only those; else the newest of each name."""
    plans = document_sources.storyboards(database)
    files = [file for file in files if file.id not in plans]
    sent = {str(row[0]) for row in database.execute("SELECT file_id FROM sent_files")}
    sending = {file.task_id for file in files if file.id in sent}
    named: set[tuple[str, str]] = set()
    kept: list[PublishedFile] = []
    for file in files:
        if file.task_id in sending:
            if file.id in sent:
                kept.append(file)
        elif (file.task_id, file.name) not in named:
            named.add((file.task_id, file.name))
            kept.append(file)
    return kept


def delete(database: sqlite3.Connection, file_id: str) -> bool:
    """Remove a file, its PDF copy and their rendered previews."""
    with transaction(database):
        if find(database, file_id) is None:
            return False
        copies = database.execute(
            "SELECT id FROM published_files WHERE copy_of=?", (file_id,)
        ).fetchall()
        for removed in [file_id, *(row[0] for row in copies)]:
            (paths.published_dir() / removed).unlink(missing_ok=True)
            (paths.published_dir() / (removed + ".pdf")).unlink(missing_ok=True)
            for preview in paths.published_dir().glob(removed + ".*.pdf"):
                preview.unlink(missing_ok=True)
            database.execute("DELETE FROM published_files WHERE id=?", (removed,))
    return True
