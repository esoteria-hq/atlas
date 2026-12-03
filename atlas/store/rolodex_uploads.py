"""The files the user hands in for the Rolodex (a CRM's CSV export, LinkedIn's connections file),
kept as they came until a reading reads them into pages: saved, read a few lines at a time, and
which wait (.scratch/rolodex-wiki/spec.md, Features that read the Rolodex: uploads become a
reading's input). A reading logs `upload | <id> read` once it has read one."""

import csv
import io
import json
import os
import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from atlas import paths
from atlas.folder_delete import delete_folder
from atlas.store import rolodex_log

type UploadKind = Literal["csv", "linkedin"]
# The largest file kept, in bytes.
MOST_BYTES = 5 * 1024 * 1024
_READ = re.compile(r"(?P<id>u_[0-9a-f]{12}) read")
# LinkedIn's Connections.csv starts its table at this header, under notes of its own.
_LINKEDIN_HEADER = re.compile(r"\s*first name\s*,\s*last name\s*(,|$)", re.IGNORECASE)


@dataclass(frozen=True)
class Upload:
    id: str
    name: str
    kind: UploadKind
    # Its lines that hold something, the header and LinkedIn's notes included.
    lines: int
    at: float
    # The rows of the parts of the same file kept before it, already read when it came.
    earlier: int = 0


def save(name: str, text: str, *, kind: UploadKind, continues: bool, now: float) -> Upload:
    """Keep a file handed in; with `continues`, a later part of the newest file of `kind`: added
    to it (its header line left off) while no reading has read it, else kept on its own to wait
    for the next reading, counting the rows of the file it continues (`rows`). Raises ValueError,
    in the user's words, for one too large or empty, and for a LinkedIn file without the header
    LinkedIn's connections start at."""
    if len(text.encode("utf-8")) > MOST_BYTES:
        raise ValueError("That file is over 5 MB: export fewer rows at a time.")
    if not text.strip():
        raise ValueError("That file is empty.")
    if kind == "linkedin" and not any(_LINKEDIN_HEADER.match(line) for line in text.splitlines()):
        raise ValueError(
            "That isn't LinkedIn's connections file: drop the zip LinkedIn sent you, or the"
            " Connections.csv in it."
        )
    folder = _folder()
    newest = _newest(kind) if continues else None
    if newest is not None and newest.id not in _read():
        part = text.split("\n", 1)[1] if "\n" in text else ""
        with (folder / f"{newest.id}.csv").open("a", encoding="utf-8", newline="\n") as file:
            file.write(("" if part.startswith("\n") else "\n") + part)
        upload = Upload(newest.id, newest.name, kind, newest.lines + _count(part), newest.at)
    else:
        earlier = rows(newest) if newest is not None else 0
        upload = Upload(f"u_{uuid.uuid4().hex[:12]}", name, kind, _count(text), now, earlier)
        (folder / f"{upload.id}.csv").write_text(text, encoding="utf-8", newline="\n")
    record = folder / f"{upload.id}.json.writing"
    record.write_text(json.dumps(upload.__dict__), encoding="utf-8")
    record.replace(folder / f"{upload.id}.json")
    return upload


def waiting() -> list[Upload]:
    """The files no reading has read yet, oldest first."""
    read = _read()
    return [upload for upload in _all() if upload.id not in read]


def lines(upload_id: str, start: int, count: int) -> tuple[Upload, list[str]] | None:
    """Lines [start, start + count) of an upload, numbered from 1; None for an unknown id."""
    upload = next((u for u in _all() if u.id == upload_id), None)
    if upload is None:
        return None
    text = (_folder() / f"{upload_id}.csv").read_text(encoding="utf-8")
    kept = [line for line in text.splitlines() if line.strip()]
    return upload, kept[max(start, 1) - 1 : max(start, 1) - 1 + count]


def rows(upload: Upload) -> int:
    """The people or rows of the file the user handed in: an upload's CSV records under its
    header that hold something (a quoted cell may run over lines), and those of the parts of the
    same file kept before it. LinkedIn's notes above its header are no connections."""
    text = (_folder() / f"{upload.id}.csv").read_text(encoding="utf-8")
    try:
        records = [
            ",".join(record)
            for record in csv.reader(io.StringIO(text, newline=""))
            if any(cell.strip() for cell in record)
        ]
    except csv.Error:
        # A file CSV can't read (a cell past csv's field limit) is counted by its lines.
        records = [line for line in text.splitlines() if line.strip()]
    header = 0
    if upload.kind == "linkedin":
        header = next((i for i, r in enumerate(records) if _LINKEDIN_HEADER.match(r)), 0)
    return upload.earlier + max(len(records) - header - 1, 0)


def last_linkedin() -> Upload | None:
    return _newest("linkedin")


def forget_all() -> None:
    """Delete every file handed in, read or not: the user's Forget everything."""
    delete_folder(paths.rolodex_uploads_dir())


def _read() -> set[str]:
    return {
        match["id"]
        for entry in rolodex_log.entries()
        if entry.kind == "upload"
        for match in _READ.finditer(entry.what)
    }


def _all() -> list[Upload]:
    found: list[Upload] = []
    for file in _folder().glob("*.json"):
        try:
            found.append(Upload(**json.loads(file.read_text(encoding="utf-8"))))
        except (ValueError, TypeError):
            # A record a stop cut short before records were written whole: its file waits for
            # the user to hand it in again, and the others still wait.
            continue
    return sorted(found, key=lambda upload: upload.at)


def _newest(kind: UploadKind) -> Upload | None:
    of_kind = [upload for upload in _all() if upload.kind == kind]
    return of_kind[-1] if of_kind else None


def _count(text: str) -> int:
    return sum(1 for line in text.splitlines() if line.strip())


def _folder() -> Path:
    folder = paths.rolodex_uploads_dir()
    folder.mkdir(parents=True, exist_ok=True)
    os.chmod(folder, 0o700)
    return folder
