"""Current ready meeting evidence, and the promises on the Rolodex's pages, awaiting direct
proactive investigation (.scratch/rolodex-wiki/spec.md, Features that read the Rolodex).

A promise is one item of a person page's `owes`, named `<page path>#<what>`. It is open while it
is on the page; its version is a digest of the item, so a changed item (a new due date, a new
source) is observed again. Only a promise the user is in touch about is followed: its page's last
touch, or its due date, within `RECENT_DAYS`, since the first fill reads years back. A promise
Atlas observed that leaves its page is observed once more as closed (`closed:<its last
version>`), unless the outcome that tracked it already settled it. Code reads the promise and its
source note, never the email or meeting behind it: proactive Atlas fetches that itself."""

import datetime
import hashlib
import json
import sqlite3
import uuid
from dataclasses import asdict, dataclass
from typing import Any, cast

from atlas.config import rep_timezone
from atlas.store import meetings, observations, rolodex_pages, write_ups
from atlas.store.rolodex_page_index import IndexedPage

SOURCE = "atlas.commitment"
_CLOSED = "closed:"
# Marks a promise followed again after it left its page and came back: `<version>~again<n>`.
_AGAIN = "~again"
# The most promises observed in one pass.
_MOST = 20
# How recent a promise's last touch or due date is for Atlas to follow it (the old Rolodex's first
# read opened promises from this far back too).
RECENT_DAYS = 30
_PURPOSE = (
    "Read the promise's source note, then the email, meeting or message it names, live, before"
    " related Open items. Reuse promise and outcome identity. A promise fulfilled may finish one"
    " stage. Preserve user corrections and closed promises. Informational mail,"
    " acknowledgements and auto-replies do not imply expected replies. Unavailable or uncertain"
    " evidence cannot prove the whole outcome done."
)
_CLOSED_PURPOSE = (
    "This promise left the person's Rolodex page: it was kept, dropped or corrected. Read the"
    " page and its history for which, then the related Open items. Unavailable or uncertain"
    " evidence cannot prove the whole outcome done."
)


@dataclass(frozen=True)
class Owed:
    """One promise on a person's page, as the page says it now."""

    resource: str
    page: str
    person: str
    who: str
    what: str
    due: str | None
    source: str

    @property
    def version(self) -> str:
        item = [self.who, self.what, self.due, self.source]
        return hashlib.sha256(json.dumps(item).encode()).hexdigest()[:16]


def ready_meetings(database: sqlite3.Connection, now: float) -> list[observations.Observation]:
    rows = database.execute(
        "SELECT b.meeting_id,b.id,b.body,b.transcript_json FROM briefs b "
        "JOIN write_up_parts p ON p.write_up_id=b.id AND p.state='ready' "
        "WHERE b.kind='post' AND b.stale=0 AND b.id=(SELECT newest.id FROM briefs newest "
        "WHERE newest.meeting_id=b.meeting_id AND newest.kind='post' AND newest.stale=0 "
        "AND newest.body<>'' ORDER BY newest.created_at DESC,newest.rowid DESC LIMIT 1) "
        "AND NOT EXISTS(SELECT 1 FROM "
        "proactive_observations o WHERE o.source='atlas.meeting' AND o.resource=b.meeting_id "
        "AND o.version=b.id) ORDER BY b.created_at,b.rowid LIMIT 20"
    ).fetchall()
    found: list[observations.Observation] = []
    for meeting_id, write_up_id, _body, _transcript in rows:
        context = meeting_context(database, meeting_id, write_up_id)
        if context is None:
            continue
        found.append(
            observations.Observation(
                "atlas.meeting", "local", meeting_id, write_up_id, now, context
            )
        )
    return found


def owed_now() -> list[Owed]:
    """Every promise on the person pages, page by page in the pages' order; a page naming the
    same thing twice holds it once."""
    found: dict[str, Owed] = {}
    for page in rolodex_pages.listed("person"):
        for each in _owed_on(page):
            found.setdefault(each.resource, each)
    return list(found.values())


def owed(resource: str) -> Owed | None:
    """The promise `resource` names, while it is on its page (read from that page alone)."""
    page = rolodex_pages.indexed(resource.partition("#")[0])
    if page is None:
        return None
    return next((each for each in _owed_on(page) if each.resource == resource), None)


def _owed_on(page: IndexedPage) -> list[Owed]:
    found: list[Owed] = []
    for item in cast("list[object]", page.top.get("owes") or []):
        if not isinstance(item, dict):
            continue
        owed = cast("dict[str, Any]", item)
        due = owed.get("due")
        found.append(
            Owed(
                f"{page.path}#{owed.get('what', '')}",
                page.path,
                page.name,
                str(owed.get("who", "")),
                str(owed.get("what", "")),
                None if due is None else str(due),
                str(owed.get("source", "")),
            )
        )
    return found


def pending_promises(database: sqlite3.Connection, now: float) -> list[observations.Observation]:
    """Promises to observe now, at most `_MOST`: each open one not yet observed at its version,
    and each one observed before that has since left its page."""
    latest = _latest_versions(database)
    current = owed_now()
    zone = rep_timezone() or datetime.UTC
    since = datetime.datetime.fromtimestamp(now, zone).date() - datetime.timedelta(days=RECENT_DAYS)
    touched = {p.path: _day(p.top.get("last_touch")) for p in rolodex_pages.listed("person")}
    found: list[observations.Observation] = []
    for each in current:
        days = [day for day in (touched.get(each.page), _day(each.due)) if day is not None]
        if not any(day >= since for day in days):
            continue
        version = each.version
        if latest.get(each.resource) == _CLOSED + version:
            # Back on its page after it left: followed again, as a version of its own.
            version = f"{version}{_AGAIN}{_count(database, each.resource)}"
        if not _observed(database, each.resource, version):
            found.append(_observation(each.resource, version, now, _open_context(each)))
    on_pages = {each.resource for each in current}
    for resource, version in latest.items():
        if resource not in on_pages and not version.startswith(_CLOSED):
            closed = _CLOSED + version
            found.append(_observation(resource, closed, now, _closed_context(resource)))
    return found[:_MOST]


def is_current(database: sqlite3.Connection, observation: observations.Observation) -> bool:
    if observation.source == "atlas.meeting":
        parts = write_ups.of_meeting(database, observation.resource)
        return bool(parts and parts.write_up_id == observation.version)
    if observation.source == SOURCE:
        now = owed(observation.resource)
        if observation.version.startswith(_CLOSED):
            return now is None
        return now is not None and now.version == _open_version(observation.version)
    return False


def current_context(observation: observations.Observation) -> dict[str, object] | None:
    """The promise's context as it stands now; None once the observation is out of date."""
    if observation.version.startswith(_CLOSED):
        return _closed_context(observation.resource) if owed(observation.resource) is None else None
    now = owed(observation.resource)
    if now is None or now.version != _open_version(observation.version):
        return None
    return _open_context(now)


def settle(
    database: sqlite3.Connection, resource: str, status: str, evidence: str, now: float
) -> None:
    """The outcome tracking a promise resolved, in the caller's transaction: its leaving the page
    (when the next reading takes it off) counts as observed, so it starts no new investigation."""
    on_page = owed(resource)
    version = on_page.version if on_page else _latest_versions(database).get(resource)
    version = None if version is None else _open_version(version)
    if version is None or version.startswith(_CLOSED):
        return
    database.execute(
        "INSERT OR IGNORE INTO proactive_observations(id,source,connection_id,resource,version,"
        "occurred_at,received_at,context_json,origin_kind,admitted,stage) "
        "VALUES(?,?,'local',?,?,?,?,?,'event',1,'admitted')",
        (
            uuid.uuid4().hex,
            SOURCE,
            resource,
            _CLOSED + version,
            now,
            now,
            json.dumps({"closed_by_open_item": True, "status": status, "evidence": evidence}),
        ),
    )


def meeting_context(
    database: sqlite3.Connection, meeting_id: str, write_up_id: str
) -> dict[str, object] | None:
    parts = write_ups.of_meeting(database, meeting_id)
    row = database.execute(
        "SELECT body,transcript_json FROM briefs WHERE id=? AND stale=0", (write_up_id,)
    ).fetchone()
    if parts is None or parts.write_up_id != write_up_id or row is None:
        return None
    recording = meetings.latest_recording(database, meeting_id)
    return {
        "event": "meeting.write_up.ready",
        "meeting": meetings.meeting(database, meeting_id),
        "recording_id": (meetings.latest_recording(database, meeting_id) or {}).get("id"),
        "write_up_id": write_up_id,
        "write_up": row[0],
        "transcript": json.loads(row[1] or "[]"),
        "current_recording": {
            "id": recording["id"],
            "state": recording["state"],
            "problem": recording["problem"],
        }
        if recording
        else None,
        "current_transcript": recording["turns"]
        if recording and recording["state"] == "ready"
        else None,
        "current_transcript_complete": bool(recording and recording["state"] == "ready"),
        "validated_parts": asdict(parts),
        "purpose": "Read current_transcript and validated quotes before related Open items. "
        "The retained transcript belongs to the write-up edition; speaker corrections may "
        "make current_transcript different. Missing/pending current transcripts are explicit "
        "and cannot prove fulfilment. "
        "Reuse stable promise/outcome identities across rewrites; verified promise "
        "completion may finish a stage rather than the whole outcome. "
        "Unbacked quotes and incomplete extraction never establish a promise.",
    }


def _open_context(each: Owed) -> dict[str, object]:
    note = rolodex_pages.read(each.source) if each.source.startswith("raw/") else None
    return {
        "event": "quoted_promise.changed",
        "promise": {**asdict(each), "state": "open"},
        "source_note": note.text if note else None,
        "purpose": _PURPOSE,
    }


def _closed_context(resource: str) -> dict[str, object]:
    page, _, what = resource.partition("#")
    shown = rolodex_pages.indexed(page)
    return {
        "event": "quoted_promise.changed",
        "promise": {
            "resource": resource,
            "page": page,
            "person": shown.name if shown else None,
            "what": what,
            "state": "closed",
        },
        "purpose": _CLOSED_PURPOSE,
    }


def _observation(
    resource: str, version: str, now: float, context: dict[str, object]
) -> observations.Observation:
    return observations.Observation(SOURCE, "local", resource, version, now, context)


def _open_version(version: str) -> str:
    """The page's version a promise was observed at, past any `~again` mark."""
    return version.split(_AGAIN, 1)[0]


def _count(database: sqlite3.Connection, resource: str) -> int:
    (n,) = database.execute(
        "SELECT count(*) FROM proactive_observations WHERE source=? AND resource=?",
        (SOURCE, resource),
    ).fetchone()
    return int(n)


def _day(value: object) -> datetime.date | None:
    """A date the page holds; None for anything else ("next week")."""
    if isinstance(value, datetime.date):
        return value
    try:
        return datetime.date.fromisoformat(str(value)) if value else None
    except ValueError:
        return None


def _observed(database: sqlite3.Connection, resource: str, version: str) -> bool:
    return (
        database.execute(
            "SELECT 1 FROM proactive_observations WHERE source=? AND connection_id='local' "
            "AND resource=? AND version=?",
            (SOURCE, resource, version),
        ).fetchone()
        is not None
    )


def _latest_versions(database: sqlite3.Connection) -> dict[str, str]:
    """Each promise on a page observed before, by its latest observed version (promises the
    Rolodex kept before its pages were named otherwise and are not followed)."""
    latest: dict[str, str] = {}
    for resource, version in database.execute(
        "SELECT resource,version FROM proactive_observations WHERE source=? "
        "AND connection_id='local' AND resource LIKE 'people/%#%' ORDER BY received_at,rowid",
        (SOURCE,),
    ):
        latest[str(resource)] = str(version)
    return latest
