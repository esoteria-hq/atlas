"""The email drafts Atlas saved in the user's own mail (`SaveEmailDraft`), kept for What Atlas
did."""

import json
import sqlite3
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from email.utils import getaddresses

from atlas.store.db import transaction


@dataclass(frozen=True)
class SavedDraft:
    id: str
    session_id: str
    account: str
    recipients: tuple[str, ...]
    subject: str
    at: float


def _normalized_recipients(recipients: Iterable[str]) -> tuple[str, ...]:
    addresses = [addr.strip().lower() for _, addr in getaddresses(list(recipients)) if addr.strip()]
    if addresses:
        return tuple(sorted(addresses))
    return tuple(sorted(each.strip().lower() for each in recipients if each.strip()))


def keep(
    database: sqlite3.Connection,
    *,
    session_id: str,
    account: str,
    recipients: list[str],
    subject: str,
    now: float,
    connection_id: str | None = None,
    thread_id: str | None = None,
    draft_id: str | None = None,
    draft_version: str | None = None,
) -> None:
    """Record a saved draft; a draft saved again under the same id is the same record, moved to
    now, with its new version."""
    with transaction(database):
        if draft_id is not None and connection_id is not None:
            if thread_id is not None:
                updated = database.execute(
                    "UPDATE saved_drafts SET session_id = ?, recipients = ?, subject = ?, at = ?,"
                    " draft_version = ? WHERE connection_id = ? AND thread_id = ? AND draft_id = ?",
                    (
                        session_id,
                        json.dumps(recipients),
                        subject,
                        now,
                        draft_version,
                        connection_id,
                        thread_id,
                        draft_id,
                    ),
                ).rowcount
            else:
                updated = database.execute(
                    "UPDATE saved_drafts SET session_id = ?, recipients = ?, subject = ?, at = ?,"
                    " draft_version = ? WHERE connection_id = ? AND thread_id IS NULL"
                    " AND draft_id = ?",
                    (
                        session_id,
                        json.dumps(recipients),
                        subject,
                        now,
                        draft_version,
                        connection_id,
                        draft_id,
                    ),
                ).rowcount
            if updated:
                return
        database.execute(
            "INSERT INTO saved_drafts (id, session_id, account, recipients, subject, at,"
            " connection_id, thread_id, draft_id, draft_version)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                uuid.uuid4().hex,
                session_id,
                account,
                json.dumps(recipients),
                subject,
                now,
                connection_id,
                thread_id,
                draft_id,
                draft_version,
            ),
        )


def on_thread(
    database: sqlite3.Connection, connection_id: str, thread_id: str
) -> tuple[str, str | None] | None:
    """The id in the user's mail of the draft Atlas saved last in the thread, with its version as
    Atlas left it (None when unknown); None for none."""
    row = database.execute(
        "SELECT draft_id, draft_version FROM saved_drafts WHERE connection_id = ? AND"
        " thread_id = ? AND draft_id IS NOT NULL ORDER BY at DESC, rowid DESC LIMIT 1",
        (connection_id, thread_id),
    ).fetchone()
    return None if row is None else (str(row[0]), None if row[1] is None else str(row[1]))


def by_draft_id(
    database: sqlite3.Connection, connection_id: str, draft_id: str
) -> tuple[str, str | None] | None:
    """The latest version Atlas saved for `draft_id` on `connection_id`; None when not recorded."""
    row = database.execute(
        "SELECT draft_id, draft_version FROM saved_drafts WHERE connection_id = ?"
        " AND draft_id = ? ORDER BY at DESC, rowid DESC LIMIT 1",
        (connection_id, draft_id),
    ).fetchone()
    return None if row is None else (str(row[0]), None if row[1] is None else str(row[1]))


def matching(
    database: sqlite3.Connection,
    *,
    session_id: str,
    connection_id: str,
    recipients: list[str],
    subject: str,
) -> tuple[str, str | None] | None:
    """The newest non-thread draft Atlas saved in `session_id` on `connection_id` for the same
    recipients and subject, with its version as Atlas left it; None when none matches."""
    wanted_recipients = _normalized_recipients(recipients)
    wanted_subject = subject.strip().lower()
    rows = database.execute(
        "SELECT recipients, subject, draft_id, draft_version FROM saved_drafts"
        " WHERE session_id = ? AND connection_id = ? AND thread_id IS NULL"
        " AND draft_id IS NOT NULL ORDER BY at DESC, rowid DESC",
        (session_id, connection_id),
    ).fetchall()
    for stored_recipients, stored_subject, draft_id, draft_version in rows:
        if (
            str(stored_subject).strip().lower() == wanted_subject
            and _normalized_recipients(json.loads(stored_recipients)) == wanted_recipients
        ):
            return (str(draft_id), None if draft_version is None else str(draft_version))
    return None


def all_saved(database: sqlite3.Connection) -> list[SavedDraft]:
    return [
        SavedDraft(str(r[0]), str(r[1]), str(r[2]), tuple(json.loads(r[3])), str(r[4]), float(r[5]))
        for r in database.execute(
            "SELECT id, session_id, account, recipients, subject, at FROM saved_drafts"
        )
    ]
