"""Retained calendar occurrences, recordings and their saved Page ask association."""

import hashlib
import json
import sqlite3
import uuid
from collections.abc import Collection, Sequence
from datetime import datetime
from typing import Any

from atlas.store.connections import Connection
from atlas.store.db import transaction
from atlas.store.lifecycles import RECORDINGS, RecordingState

type Json = dict[str, Any]

# The connection a meeting (`meetings m`) is read through now: the one its snapshot names
# (`save_meeting`), else, for a row written without one, the one it was first saved under.
READ_THROUGH = "coalesce(json_extract(m.snapshot, '$.connection_id'), m.connection_id)"


def save_meeting(
    database: sqlite3.Connection,
    snapshot: Json,
    *,
    connection_id: str | None,
    calendar_id: str | None = None,
    event_id: str | None = None,
    account: str | None = None,
) -> Json:
    """Upsert an occurrence without changing its recording or conversation identity. A meeting
    keeps the connection, calendar and event it was first saved under; its snapshot names the
    connection it is read through now (`calendar_reference`). `account` names the calendar
    account it came from (`calendar_account`): the same event from a new connection of that
    account, the account removed and connected again, is the meeting Atlas already keeps, its
    briefs, recordings and chat with it (ESO-333). Its row is left as it was, so the release
    before, which knows meetings by their first connection, still saves the event beside it."""
    with transaction(database):
        meeting_id = snapshot.get("id") or _meeting_id_for(
            database, connection_id, calendar_id, event_id, account
        )
        snapshot = {**snapshot, "id": meeting_id, "connection_id": connection_id}
        database.execute(
            "INSERT INTO meetings (id, connection_id, calendar_id, event_id, snapshot, account)"
            " VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET snapshot=excluded.snapshot,"
            " account=coalesce(excluded.account, meetings.account)",
            (meeting_id, connection_id, calendar_id, event_id, json.dumps(snapshot), account),
        )
    return snapshot


def calendar_account(connection: Connection) -> str:
    """The calendar account a meeting came from, as `save_meeting` keeps it, the same for every
    connection of that account. The migration that added it
    (`202611261200_meetings_know_their_account.sql`) spells it the same way."""
    return f"{connection.provider}:{connection.account_key}"


def provider_of(account: str) -> str:
    """The provider of a calendar account `calendar_account` spelled."""
    return account.partition(":")[0]


def account_of(database: sqlite3.Connection, meeting_id: str) -> str | None:
    """The calendar account the meeting came from; None for one saved before meetings named
    theirs whose connection was already gone, or one on no calendar."""
    row = database.execute("SELECT account FROM meetings WHERE id=?", (meeting_id,)).fetchone()
    return row[0] if row else None


def _meeting_id_for(
    database: sqlite3.Connection,
    connection_id: str | None,
    calendar_id: str | None,
    event_id: str | None,
    account: str | None,
) -> str:
    """The id of the meeting Atlas keeps for this event: the one first saved through this
    connection, else the one the same account's earlier connection left, else a new one."""
    identity = json.dumps([connection_id, calendar_id, event_id])
    if connection_id is None or event_id is None:
        return uuid.uuid5(uuid.NAMESPACE_URL, identity).hex
    row = database.execute(
        "SELECT id FROM meetings WHERE connection_id=? AND calendar_id IS ? AND event_id=?",
        (connection_id, calendar_id, event_id),
    ).fetchone()
    if row is None and account:
        row = database.execute(
            "SELECT id FROM meetings WHERE account=? AND calendar_id IS ? AND event_id=?"
            " ORDER BY rowid DESC LIMIT 1",
            (account, calendar_id, event_id),
        ).fetchone()
    if row:
        return str(row[0])
    return uuid.uuid5(uuid.NAMESPACE_URL, identity).hex


def meeting(database: sqlite3.Connection, meeting_id: str) -> Json | None:
    row = database.execute("SELECT snapshot FROM meetings WHERE id=?", (meeting_id,)).fetchone()
    return json.loads(row[0]) if row else None


def of_event(
    database: sqlite3.Connection, event_id: str, connection_ids: Sequence[str]
) -> str | None:
    """Atlas's id of the meeting Atlas keeps for the calendar event `event_id`, on the first of
    `connection_ids` it is read through now."""
    for connection_id in connection_ids:
        row = database.execute(
            f"SELECT m.id FROM meetings m WHERE m.event_id=? AND {READ_THROUGH}=?",
            (event_id, connection_id),
        ).fetchone()
        if row:
            return str(row[0])
    return None


def calendar_reference(
    database: sqlite3.Connection, meeting_id: str
) -> tuple[str, str, str] | None:
    """The connection a calendar meeting is read through now, its calendar and its event; None
    for a meeting on no calendar."""
    row = database.execute(
        f"SELECT {READ_THROUGH}, m.calendar_id, m.event_id FROM meetings m WHERE m.id=?",
        (meeting_id,),
    ).fetchone()
    return (row[0], row[1], row[2]) if row and all(row) else None


def kept_between(database: sqlite3.Connection, start: float, end: float) -> list[tuple[str, str]]:
    """The meetings Atlas keeps from a calendar that start from `start` until `end`, each by its
    id with the snapshot kept, in id order: as the last listing of their days left them, or a
    later one changed them."""
    found: list[tuple[str, str]] = []
    for meeting_id, at, snapshot in database.execute(
        "SELECT id, json_extract(snapshot, '$.start'), snapshot FROM meetings"
        " WHERE connection_id IS NOT NULL ORDER BY id"
    ):
        try:
            starts = datetime.fromisoformat(str(at)).timestamp()
        except ValueError:
            continue
        if start <= starts < end:
            found.append((meeting_id, snapshot))
    return found


def retained(database: sqlite3.Connection) -> list[Json]:
    """The meetings Atlas keeps for their recordings, leaving out one whose recordings are all
    strays (`stray`). Every Calendar read lists these, so only a recording that could be a stray
    (ready, its meeting on no calendar) has its transcript read, and only while its meeting has
    no other recording that keeps it."""
    kept: dict[str, Json] = {}
    for meeting_id, snapshot, recording_id, could_be_stray in database.execute(
        "SELECT m.id, m.snapshot, r.id, r.state='ready' AND ("
        " coalesce(m.connection_id, '')='' OR coalesce(m.calendar_id, '')=''"
        " OR coalesce(m.event_id, '')='') AS could_be_stray"
        " FROM meetings m JOIN recordings r ON r.meeting_id=m.id ORDER BY could_be_stray"
    ).fetchall():
        if meeting_id in kept:
            continue
        if not could_be_stray or (
            (record := recording(database, recording_id)) and not stray(database, record)
        ):
            kept[meeting_id] = json.loads(snapshot)
    return list(kept.values())


def register(
    database: sqlite3.Connection, metadata: Json, on_calendar: Collection[str] = ()
) -> Json:
    """Register once; a changed digest or meeting on a repeated id is refused. A recording that
    names no meeting is filed under the one of `on_calendar` it was made in (`_made_in`), else
    under an unscheduled meeting of its own."""
    recording_id = str(metadata["recording_id"])
    current = recording(database, recording_id)
    if current:
        if current["sha256"] != metadata["sha256"] or current["metadata"] != metadata:
            raise ValueError("That recording id already belongs to different audio or metadata.")
        return current
    meeting_id = metadata.get("meeting_id") or _made_in(
        database, on_calendar, metadata["started_at"], metadata["ended_at"]
    )
    if meeting_id is None:
        meeting_id = save_meeting(
            database, _unscheduled(recording_id, metadata["title"], metadata), connection_id=None
        )["id"]
    if meeting(database, meeting_id) is None:
        raise ValueError("Atlas cannot find this meeting.")
    with transaction(database):
        database.execute(
            "INSERT INTO recordings(id, meeting_id, metadata, sha256, state) VALUES (?,?,?,?,?)",
            (recording_id, meeting_id, json.dumps(metadata), metadata["sha256"], "pending"),
        )
    result = recording(database, recording_id)
    assert result is not None
    return result


def _unscheduled(recording_id: str, title: str, metadata: Json) -> Json:
    """The meeting of a recording no calendar meeting holds, named `title`."""
    return {
        "id": f"recording-{recording_id}",
        "title": title,
        "start": metadata["started_at"],
        "end": metadata["ended_at"],
        "attendees": [],
        "off_calendar": True,
    }


def _made_in(
    database: sqlite3.Connection, on_calendar: Collection[str], started: str, ended: str
) -> str | None:
    """The calendar meeting a recording that names none was made in, among `on_calendar` (the
    selected calendar's meetings at its time, as just read, so a meeting since moved or cancelled
    and another account's copy of the same event aren't among them): one the user accepted, not
    all-day, that holds more than half the recording; None when none does or two hold it alike.
    The menu bar's Record names no meeting (live 2026-11-10 a recording of the Daily Catch-Up,
    started six minutes in, was written up as "Unscheduled meeting")."""
    start, end = datetime.fromisoformat(started), datetime.fromisoformat(ended)
    half = (end - start).total_seconds() / 2
    held: dict[str, float] = {}
    for meeting_id in on_calendar:
        found = meeting(database, meeting_id)
        if found is None or found.get("all_day") or not found.get("accepted"):
            continue
        shared = min(end, datetime.fromisoformat(found["end"])) - max(
            start, datetime.fromisoformat(found["start"])
        )
        if shared.total_seconds() > half:
            held[meeting_id] = shared.total_seconds()
    ranked = sorted(held.items(), key=lambda each: -each[1])
    if not ranked or (len(ranked) > 1 and ranked[0][1] == ranked[1][1]):
        return None
    return ranked[0][0]


def recording(database: sqlite3.Connection, recording_id: str) -> Json | None:
    row = database.execute(
        "SELECT id, meeting_id, metadata, sha256, state, problem, turns, speaker_bleed"
        " FROM recordings WHERE id=?",
        (recording_id,),
    ).fetchone()
    if row is None:
        return None
    return {
        "id": row[0],
        "meeting_id": row[1],
        "metadata": json.loads(row[2]),
        "sha256": row[3],
        "state": row[4],
        "problem": row[5],
        "turns": json.loads(row[6]),
        "speaker_bleed": bool(row[7]),
    }


def no_speech(record: Json) -> bool:
    """A finished transcript in which nobody said anything: not one turn with words."""
    return record["state"] == "ready" and not any(
        str(turn.get("text", "")).strip() for turn in record["turns"]
    )


def stray(database: sqlite3.Connection, record: Json) -> bool:
    """A recording started by mistake: nobody spoke on it (`no_speech`) and no calendar meeting
    holds it. It gets no write-up and no place on the Calendar (live 2026-11-17 two of them
    stayed there as "Unscheduled meeting"); a calendar meeting's silent recording still says
    nobody spoke."""
    return no_speech(record) and calendar_reference(database, record["meeting_id"]) is None


def latest_recording(database: sqlite3.Connection, meeting_id: str) -> Json | None:
    rows = database.execute("SELECT id FROM recordings WHERE meeting_id=?", (meeting_id,))
    records = [recording(database, row[0]) for row in rows]
    return max(
        (r for r in records if r),
        key=lambda r: datetime.fromisoformat(r["metadata"]["started_at"]),
        default=None,
    )


def latest_recorded_meeting(database: sqlite3.Connection) -> str | None:
    """The meeting whose ready transcript was recorded last, or None before any is ready; a
    stray recording (`stray`) is none."""
    rows = database.execute("SELECT id FROM recordings WHERE state='ready'").fetchall()
    records = [r for row in rows if (r := recording(database, row[0])) and not stray(database, r)]
    latest = max(
        records,
        key=lambda r: datetime.fromisoformat(r["metadata"]["started_at"]),
        default=None,
    )
    return latest["meeting_id"] if latest else None


def set_recording(
    database: sqlite3.Connection,
    recording_id: str,
    state: RecordingState,
    *,
    turns: list[Json] | None = None,
    speaker_bleed: bool | None = None,
    problem: str | None = None,
    announce: bool = True,
) -> bool:
    """Keep a recording's state and turns, and with a new transcript whether its mic heard the
    speakers (`speaker_bleed`; None keeps what it was). A ready transcript is announced for its
    write-up unless `announce` is off: a speaker's corrected name isn't a new transcript, and the
    user asks for the rewrite (`write_up.rewrite`). False, changing nothing, for a recording that
    can't move to `state` from where it is (`lifecycles.RECORDINGS`)."""
    with transaction(database):
        if not RECORDINGS.move(database, recording_id, state, sets={"problem": problem}):
            return False
        if turns is not None:
            database.execute(
                "UPDATE recordings SET turns=? WHERE id=?", (json.dumps(turns), recording_id)
            )
        if speaker_bleed is not None:
            database.execute(
                "UPDATE recordings SET speaker_bleed=? WHERE id=?", (speaker_bleed, recording_id)
            )
        if state == "ready" and announce:
            saved = recording(database, recording_id)
            assert saved is not None
            payload = json.dumps(saved, sort_keys=True)
            version = hashlib.sha256(payload.encode()).hexdigest()
            database.execute(
                (
                    "INSERT OR IGNORE INTO brief_transcript_events(id,"
                    "recording_id,payload) VALUES(?,?,?)"
                ),
                (recording_id + ":" + version, recording_id, payload),
            )
    return True


def unfinished(database: sqlite3.Connection) -> list[str]:
    return [
        r[0]
        for r in database.execute(
            f"SELECT id FROM recordings WHERE state IN {RECORDINGS.sql('unfinished')}"
        )
    ]


def chat_session(database: sqlite3.Connection, meeting_id: str) -> str | None:
    row = database.execute(
        "SELECT chat_session_id FROM meetings WHERE id=?", (meeting_id,)
    ).fetchone()
    return row[0] if row else None


def bind_chat(database: sqlite3.Connection, meeting_id: str, session_id: str) -> None:
    with transaction(database):
        database.execute(
            "UPDATE meetings SET chat_session_id=? WHERE id=?", (session_id, meeting_id)
        )


def rename_recording(database: sqlite3.Connection, recording_id: str, title: str) -> str:
    """Rename an off-calendar meeting without rewriting immutable upload metadata; the meeting the
    recording now belongs to. A recording Atlas filed under a calendar meeting by its time is taken
    off it (`_taken_off`); one recorded for a calendar meeting the user chose is renamed in their
    calendar."""
    record = recording(database, recording_id)
    if record is None:
        raise ValueError("Atlas cannot find this recording.")
    saved = meeting(database, record["meeting_id"])
    scheduled = calendar_reference(database, record["meeting_id"]) is not None
    if saved is None or (scheduled and record["metadata"].get("meeting_id")):
        raise ValueError("Rename scheduled meetings in your connected calendar.")
    if scheduled:
        return _taken_off(database, record, title)
    saved["title"] = title
    saved["off_calendar"] = True
    save_meeting(database, saved, connection_id=None)
    return record["meeting_id"]


def _taken_off(database: sqlite3.Connection, record: Json, title: str) -> str:
    """A recording Atlas filed under a calendar meeting by its time, which the user renamed: it
    was another meeting, so it becomes its own unscheduled one under their name, taking its
    write-ups and their promises with it."""
    own = save_meeting(
        database, _unscheduled(record["id"], title, record["metadata"]), connection_id=None
    )
    with transaction(database):
        database.execute("UPDATE recordings SET meeting_id=? WHERE id=?", (own["id"], record["id"]))
        database.execute(
            "UPDATE meeting_promises SET meeting_id=? WHERE write_up_id IN"
            " (SELECT id FROM briefs WHERE kind='post' AND source_recording_id=?)",
            (own["id"], record["id"]),
        )
        # A write-up's title is its kind, then its meeting's name ("Post-meeting brief: …").
        database.execute(
            "UPDATE briefs SET meeting_id=?, starts_at=?, title=CASE WHEN instr(title, ': ') > 0"
            " THEN substr(title, 1, instr(title, ': ') + 1) || ? ELSE ? END"
            " WHERE kind='post' AND source_recording_id=?",
            (own["id"], own["start"], title, title, record["id"]),
        )
    return str(own["id"])


def recording_title(database: sqlite3.Connection, record: Json) -> str:
    """The user's name for an unscheduled meeting, the calendar's for one Atlas found the
    recording was made in, otherwise the captured invite title."""
    saved = meeting(database, record["meeting_id"])
    own = saved and (not saved.get("connection_id") or not record["metadata"].get("meeting_id"))
    return saved["title"] if saved and own else record["metadata"]["title"]


def meeting_for_chat(database: sqlite3.Connection, session_id: str) -> str | None:
    """The retained meeting owning a hidden Page ask session, if it has one."""
    row = database.execute(
        "SELECT id FROM meetings WHERE chat_session_id=?", (session_id,)
    ).fetchone()
    return row[0] if row else None


def from_a_calendar(database: sqlite3.Connection) -> bool:
    """Whether Atlas has kept any meeting from a connected calendar."""
    return (
        database.execute(
            "SELECT 1 FROM meetings WHERE connection_id IS NOT NULL LIMIT 1"
        ).fetchone()
        is not None
    )
