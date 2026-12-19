"""Glances: the text of the Mac's front window, kept once by the id the Mac made
(docs/adr/2026-11-05-glances-are-kept-on-the-users-server.md)."""

import datetime
import sqlite3
import unicodedata
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, replace

from atlas.app_sites import APP_SITES
from atlas.store.db import transaction
from atlas.store.forgetting import Phase, Step

KEEP_DAYS = 90

_COLUMNS = "g.id, g.taken_at, g.day, g.app, g.bundle_id, g.title, g.url"
# Strip common invisible Unicode format chars (U+200E LRM, U+200F RLM, U+200B ZWSP, U+FEFF BOM)
# from stored app names when filtering in SQLite.
_APP_CLEAN_SQL = (
    "replace(replace(replace(replace(g.app, char(8206), ''), char(8207), ''),"
    " char(8203), ''), char(65279), '')"
)


def normalize_app(app: str) -> str:
    """Strip invisible Unicode format characters (such as macOS bidi marks like U+200E)
    and normalize surrounding and inner whitespace."""
    cleaned = "".join(ch for ch in app if unicodedata.category(ch) != "Cf")
    return " ".join(cleaned.split())


@dataclass(frozen=True)
class NewGlance:
    """A Glance as the Mac sent it, with the user's day it was taken on (YYYY-MM-DD)."""

    id: str
    device_id: str
    taken_at: float
    day: str
    app: str
    bundle_id: str
    title: str
    url: str | None
    text: str


@dataclass(frozen=True)
class GlanceMatch:
    id: str
    taken_at: float
    day: str
    app: str
    bundle_id: str
    title: str
    url: str | None
    snippet: str


@dataclass(frozen=True)
class KeptGlance:
    id: str
    taken_at: float
    day: str
    app: str
    bundle_id: str
    title: str
    url: str | None
    text: str


def keep(database: sqlite3.Connection, glances: Sequence[NewGlance], *, now: float) -> int:
    """Keep each Glance not kept already (by its id); how many were new."""
    if not glances:
        return 0
    with transaction(database):
        kept = database.executemany(
            "INSERT INTO glances (id, device_id, taken_at, day, app, bundle_id, title, url, text,"
            " kept_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (id) DO NOTHING",
            [
                (
                    glance.id,
                    glance.device_id,
                    glance.taken_at,
                    glance.day,
                    normalize_app(glance.app),
                    glance.bundle_id,
                    glance.title,
                    glance.url,
                    glance.text,
                    now,
                )
                for glance in glances
            ],
        )
        # SQLite's rowcount leaves out the index triggers' writes.
        return kept.rowcount


def search(
    database: sqlite3.Connection,
    expression: str,
    *,
    from_day: str | None,
    to_day: str | None,
    app: str | None,
    limit: int,
    snippet_chars: int,
) -> list[GlanceMatch]:
    """Glances matching an FTS5 expression, best match first, or every Glance newest first when it
    is empty; `from_day` and `to_day` are inclusive, `app` matches part of its name or bundle id."""
    where, args = _filters(from_day, to_day, app)
    if expression:
        rows = database.execute(
            f"SELECT {_COLUMNS}, snippet(glances_fts, -1, '>>>', '<<<', '...', ?)"
            " FROM glances_fts JOIN glances g ON g.seq = glances_fts.rowid"
            f" WHERE glances_fts MATCH ?{where} ORDER BY glances_fts.rank LIMIT ?",
            (_snippet_tokens(snippet_chars), expression, *args, limit),
        ).fetchall()
    else:
        rows = database.execute(
            f"SELECT {_COLUMNS}, substr(g.text, 1, ?) FROM glances g WHERE 1 = 1{where}"
            " ORDER BY g.taken_at DESC LIMIT ?",
            (snippet_chars, *args, limit),
        ).fetchall()
    return [_clean_match(GlanceMatch(*row)) for row in rows]


def app_days(database: sqlite3.Connection, *, since: float) -> dict[str, int]:
    """On how many different days since `since` the user had each app's signed-in site in front,
    by provider id; an app never seen is absent. It reads every Glance since: callers cache it."""
    first_day = datetime.datetime.fromtimestamp(since - 86_400, datetime.UTC).date().isoformat()
    sites = [(app, site) for app, hosts in APP_SITES.items() for site in hosts]
    rows = database.execute(
        f"WITH sites (app, site) AS (VALUES {', '.join(['(?, ?)'] * len(sites))}),"
        " pages AS (SELECT day, CASE WHEN instr(url, '//') > 0"
        "   THEN substr(url, instr(url, '//') + 2) ELSE url END AS rest FROM glances"
        "   WHERE day >= ? AND taken_at >= ? AND url IS NOT NULL AND url != ''),"
        " cut AS (SELECT day, CASE WHEN instr(rest, '/') > 0"
        "   THEN substr(rest, 1, instr(rest, '/') - 1) ELSE rest END AS rest FROM pages),"
        " hosts AS MATERIALIZED (SELECT DISTINCT day, lower(CASE WHEN instr(rest, ':') > 0"
        "   THEN substr(rest, 1, instr(rest, ':') - 1) ELSE rest END) AS host FROM cut),"
        " apps AS (SELECT DISTINCT host, app FROM (SELECT DISTINCT host FROM hosts)"
        "   JOIN sites ON host = site OR substr(host, -length(site) - 1) = '.' || site)"
        " SELECT app, count(DISTINCT day) FROM hosts JOIN apps USING (host) GROUP BY app",
        (*(value for pair in sites for value in pair), first_day, since),
    ).fetchall()
    return {app: days for app, days in rows}


def last_kept(database: sqlite3.Connection) -> int:
    """The `seq` of the Glance kept last, 0 when none ever was: a later one means more were
    kept."""
    row = database.execute("SELECT max(seq) FROM glances").fetchone()
    return int(row[0] or 0)


def read(database: sqlite3.Connection, glance_id: str) -> KeptGlance | None:
    row = database.execute(
        f"SELECT {_COLUMNS}, g.text FROM glances g WHERE g.id = ?", (glance_id,)
    ).fetchone()
    return _clean_kept(KeptGlance(*row)) if row else None


def platform_of(database: sqlite3.Connection, glance_id: str) -> str | None:
    """The platform of the Device that sent the Glance `glance_id`, as the device line names it;
    None once the Glance or that Device is gone."""
    row = database.execute(
        "SELECT d.platform FROM glances g JOIN devices d ON d.id = g.device_id WHERE g.id = ?",
        (glance_id,),
    ).fetchone()
    return row[0] if row else None


def by_day(database: sqlite3.Connection) -> list[tuple[str, list[KeptGlance]]]:
    """Every Glance kept, by the user's day (the newest day first), each day's in the order they
    were taken."""
    days: dict[str, list[KeptGlance]] = {}
    rows = database.execute(
        f"SELECT {_COLUMNS}, g.text FROM glances g ORDER BY g.day DESC, g.taken_at, g.seq"
    )
    for row in rows:
        glance = _clean_kept(KeptGlance(*row))
        days.setdefault(glance.day, []).append(glance)
    return list(days.items())


@dataclass(frozen=True)
class NewSince:
    """Glances kept after a job's read-to mark, oldest first, and the mark to keep once read."""

    glances: list[KeptGlance]
    read_to: int
    more: bool


@dataclass(frozen=True)
class SequencedGlance:
    """A kept Glance paired with its monotonic `seq` and server-side `kept_at` timestamp."""

    seq: int
    kept_at: float
    glance: KeptGlance


@dataclass(frozen=True)
class SequencedSince:
    """Glances kept after a read-to mark with sequence metadata, oldest first."""

    items: list[SequencedGlance]
    read_to: int
    more: bool


def since(database: sqlite3.Connection, read_to: int, *, chars: int) -> NewSince:
    """The Glances kept after `read_to` (a `seq`, 0 for none), oldest first, until their text
    reaches `chars`, at least one when any is new
    (docs/adr/2026-11-05-both-hourly-jobs-read-glances.md)."""
    seen = since_sequenced(database, read_to, chars=chars)
    return NewSince(
        glances=[item.glance for item in seen.items],
        read_to=seen.read_to,
        more=seen.more,
    )


def since_sequenced(database: sqlite3.Connection, read_to: int, *, chars: int) -> SequencedSince:
    """The Glances kept after `read_to` with `seq` and `kept_at`, oldest first, bounded by
    `chars` (always returning at least one when any is new)."""
    rows = database.execute(
        f"SELECT g.seq, g.kept_at, {_COLUMNS}, g.text FROM glances g WHERE g.seq > ?"
        " ORDER BY g.seq",
        (read_to,),
    )
    taken: list[SequencedGlance] = []
    used, mark, more = 0, read_to, False
    for seq, kept_at, *fields in rows:
        glance = _clean_kept(KeptGlance(*fields))
        if taken and used + len(glance.text) > chars:
            more = True
            break
        taken.append(SequencedGlance(int(seq), float(kept_at), glance))
        used, mark = used + len(glance.text), int(seq)
    return SequencedSince(items=taken, read_to=mark, more=more)


def bridge_cursor(database: sqlite3.Connection) -> int | None:
    """The last Glance `seq` processed by the proactive bridge, or None before initialization."""
    row = database.execute("SELECT read_to FROM glance_bridge_cursor WHERE one = 1").fetchone()
    return int(row[0]) if row is not None else None


def save_bridge_cursor(database: sqlite3.Connection, read_to: int, *, now: float) -> None:
    """Initialize or monotonically advance the proactive Glances bridge cursor."""
    with transaction(database):
        database.execute(
            "INSERT INTO glance_bridge_cursor (one, read_to, updated_at) VALUES (1, ?, ?)"
            " ON CONFLICT (one) DO UPDATE SET"
            " read_to = max(read_to, excluded.read_to),"
            " updated_at = excluded.updated_at",
            (read_to, now),
        )


def kept_after(database: sqlite3.Connection, read_to: int, *, by: float) -> bool:
    """Whether a Glance was kept after the read-to mark `read_to` (a `seq`) and by `by` (a
    time), so an hourly job finds new only what came before its hour."""
    row = database.execute(
        "SELECT 1 FROM glances WHERE seq > ? AND kept_at <= ? LIMIT 1", (read_to, by)
    ).fetchone()
    return row is not None


@dataclass
class _Deletes:
    times: int = 0


_DELETES = _Deletes()


def deletes() -> int:
    """How many times this process deleted Glances; a later number means some went since."""
    return _DELETES.times


def prune(database: sqlite3.Connection, *, now: float) -> int:
    """Delete the Glances taken more than `KEEP_DAYS` before `now`, with their index entries; how
    many went."""
    with transaction(database):
        went = database.execute(
            "DELETE FROM glances WHERE taken_at < ?", (now - KEEP_DAYS * 86400,)
        ).rowcount
    _DELETES.times += 1 if went else 0
    return went


def forget_holding(
    database: sqlite3.Connection, forgotten: Callable[[str], bool], *, words: Sequence[str]
) -> None:
    """Delete every Glance whose title, address or text mentions `forgotten`, then rewrite the
    index so none of their words is left; only Glances holding one of `words` are read (all when
    empty)."""
    gone = [(seq,) for seq in _holding(database, forgotten, words)]
    if not gone:
        return
    with transaction(database):
        database.executemany("DELETE FROM glances WHERE seq = ?", gone)
        database.execute("INSERT INTO glances_fts (glances_fts) VALUES ('optimize')")
    _DELETES.times += 1


def forget_all(database: sqlite3.Connection) -> None:
    """Delete every Glance and empty the index; the hourly jobs' read-to marks stay, as a `seq` is
    never used again."""
    with transaction(database):
        database.execute("DELETE FROM glances")
        database.execute("INSERT INTO glances_fts (glances_fts) VALUES ('delete-all')")
    _DELETES.times += 1


FORGETTING = (
    Step("glances", Phase.AFTER_THE_SESSIONS, lambda forgetting: forget_all(forgetting.database)),
)


def holding(
    database: sqlite3.Connection, forgotten: Callable[[str], bool], *, words: Sequence[str]
) -> bool:
    return next(iter(_holding(database, forgotten, words)), None) is not None


def _holding(
    database: sqlite3.Connection, forgotten: Callable[[str], bool], words: Sequence[str]
) -> Iterator[int]:
    if words:
        rows = database.execute(
            "SELECT g.seq, g.title, g.url, g.text FROM glances_fts"
            " JOIN glances g ON g.seq = glances_fts.rowid WHERE glances_fts MATCH ?",
            (" OR ".join(f'"{word}"*' for word in words),),
        )
    else:
        rows = database.execute("SELECT seq, title, url, text FROM glances")
    for seq, *texts in rows.fetchall():
        if _says(forgotten, texts):
            yield seq


def mentions(glance: NewGlance, forgotten: Callable[[str], bool]) -> bool:
    return _says(forgotten, (glance.title, glance.url, glance.text))


def _says(forgotten: Callable[[str], bool], texts: Sequence[str | None]) -> bool:
    return any(forgotten(text) for text in texts if text)


def _clean_match(match: GlanceMatch) -> GlanceMatch:
    return replace(match, app=normalize_app(match.app))


def _clean_kept(glance: KeptGlance) -> KeptGlance:
    return replace(glance, app=normalize_app(glance.app))


def _filters(from_day: str | None, to_day: str | None, app: str | None) -> tuple[str, list[object]]:
    where, args = "", list[object]()
    if from_day:
        where, args = where + " AND g.day >= ?", [*args, from_day]
    if to_day:
        where, args = where + " AND g.day <= ?", [*args, to_day]
    if app:
        target = normalize_app(app) or app
        where += (
            f" AND (instr(lower({_APP_CLEAN_SQL}), lower(?)) > 0 OR lower(g.bundle_id) = lower(?))"
        )
        args = [*args, target, target]
    return where, args


def _snippet_tokens(chars: int) -> int:
    # FTS5's snippet takes at most 64 tokens; a word is about six characters.
    return max(1, min(64, chars // 6))
