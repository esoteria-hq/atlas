"""Each published file's Drive file in the user's Atlas folder, and each account's Atlas folder
(docs/adr/2026-10-21-office-files-live-in-the-reps-drive.md)."""

import sqlite3
from dataclasses import dataclass
from typing import Literal, cast

from atlas.store.db import transaction

type DriveProvider = Literal["google", "microsoft"]
type DriveFileKind = Literal[
    "google_sheet", "google_doc", "google_slides", "excel", "word", "powerpoint"
]

type DriveProblem = Literal[
    "needs_reconnect", "not_connected", "too_big", "refused", "folder_shared"
]

APPS: dict[DriveFileKind, str] = {
    "google_sheet": "Google Sheets",
    "google_doc": "Google Docs",
    "google_slides": "Google Slides",
    "excel": "Excel",
    "word": "Word",
    "powerpoint": "PowerPoint",
}


@dataclass(frozen=True)
class DriveFile:
    provider: DriveProvider
    account: str
    file_id: str
    folder_id: str
    kind: DriveFileKind
    link: str
    placed_at: float
    removed_at: float | None = None
    version: str = ""

    @property
    def app(self) -> str:
        return APPS[self.kind]


def find(database: sqlite3.Connection, published_file_id: str) -> DriveFile | None:
    row = database.execute(
        "SELECT provider,account,file_id,folder_id,kind,link,placed_at,removed_at,version "
        "FROM drive_files "
        "WHERE published_file_id=?",
        (published_file_id,),
    ).fetchone()
    return DriveFile(*row) if row else None


def newest_of(
    database: sqlite3.Connection, provider: DriveProvider, account: str, file_id: str
) -> tuple[str, DriveFile] | None:
    """The newest published file whose Drive file is `file_id` in `account`'s drive, and that
    Drive file: None for a file Atlas didn't make."""
    row = database.execute(
        "SELECT d.published_file_id,d.provider,d.account,d.file_id,d.folder_id,d.kind,d.link,"
        "d.placed_at,d.removed_at,d.version FROM drive_files d JOIN published_files f "
        "ON f.id=d.published_file_id WHERE d.provider=? AND d.account=? AND d.file_id=? "
        "ORDER BY f.created_at DESC,f.rowid DESC LIMIT 1",
        (provider, account, file_id),
    ).fetchone()
    return (str(row[0]), DriveFile(*row[1:])) if row else None


def made_in(
    database: sqlite3.Connection, provider: DriveProvider, account: str
) -> list[tuple[str, str, DriveFile]]:
    """Each Drive file Atlas made in `account`'s drive with its newest published file, newest
    first."""
    rows = database.execute(
        "SELECT d.published_file_id,f.name,d.provider,d.account,d.file_id,d.folder_id,d.kind,"
        "d.link,d.placed_at,d.removed_at,d.version FROM drive_files d JOIN published_files f "
        "ON f.id=d.published_file_id WHERE d.provider=? AND d.account=? "
        "ORDER BY f.created_at DESC,f.rowid DESC",
        (provider, account),
    ).fetchall()
    seen: set[str] = set()
    made: list[tuple[str, str, DriveFile]] = []
    for row in rows:
        if row[4] not in seen:
            seen.add(row[4])
            made.append((str(row[0]), str(row[1]), DriveFile(*row[2:])))
    return made


def record(
    database: sqlite3.Connection,
    published_file_id: str,
    drive_file: DriveFile,
    *,
    problem: DriveProblem | None = None,
) -> None:
    """A `problem` of None clears any problem noted before for the published file."""
    with transaction(database):
        _note(database, published_file_id, problem, drive_file.placed_at)
        database.execute(
            "INSERT OR REPLACE INTO drive_files VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                published_file_id,
                drive_file.provider,
                drive_file.account,
                drive_file.file_id,
                drive_file.folder_id,
                drive_file.kind,
                drive_file.link,
                drive_file.placed_at,
                drive_file.removed_at,
                drive_file.version,
            ),
        )


def note_removed(database: sqlite3.Connection, drive_file: DriveFile, at: float | None) -> None:
    """`at` None marks `drive_file` there again; applies to every published file that shares it."""
    with transaction(database):
        database.execute(
            "UPDATE drive_files SET removed_at=? WHERE provider=? AND account=? AND file_id=?",
            (at, drive_file.provider, drive_file.account, drive_file.file_id),
        )


def note_problem(
    database: sqlite3.Connection, published_file_id: str, problem: DriveProblem, now: float
) -> None:
    with transaction(database):
        _note(database, published_file_id, problem, now)


def problem(database: sqlite3.Connection, published_file_id: str) -> DriveProblem | None:
    row = database.execute(
        "SELECT problem FROM drive_file_problems WHERE published_file_id=?", (published_file_id,)
    ).fetchone()
    return cast(DriveProblem, row[0]) if row else None


def _note(
    database: sqlite3.Connection, published_file_id: str, problem: DriveProblem | None, now: float
) -> None:
    if problem is None:
        database.execute(
            "DELETE FROM drive_file_problems WHERE published_file_id=?", (published_file_id,)
        )
        return
    database.execute(
        "INSERT OR REPLACE INTO drive_file_problems VALUES (?,?,?)",
        (published_file_id, problem, now),
    )


def atlas_folder(database: sqlite3.Connection, provider: DriveProvider, account: str) -> str | None:
    row = database.execute(
        "SELECT folder_id FROM atlas_folders WHERE provider=? AND account=?", (provider, account)
    ).fetchone()
    return str(row[0]) if row else None


def keep_atlas_folder(
    database: sqlite3.Connection, provider: DriveProvider, account: str, folder_id: str
) -> None:
    with transaction(database):
        database.execute(
            "INSERT OR REPLACE INTO atlas_folders VALUES (?,?,?)", (provider, account, folder_id)
        )
