"""Canvases: the user's reports, memos and dashboards Atlas builds from its kit."""

import json
import sqlite3
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from atlas.store.db import transaction

type CanvasFeedback = Literal["good", "bad"]


@dataclass(frozen=True)
class Version:
    canvas_id: str
    version: int
    source: str
    module: str
    file_id: str
    created_at: float


@dataclass(frozen=True)
class Feedback:
    rating: CanvasFeedback
    version: int | None
    at: float | None


@dataclass(frozen=True)
class Canvas:
    id: str
    title: str
    created_at: float
    updated_at: float
    draft: str | None
    draft_errors: list[dict[str, Any]] | None
    current: Version | None
    feedback: Feedback | None = None


def new(database: sqlite3.Connection, title: str, now: float) -> str:
    canvas_id = uuid.uuid4().hex
    database.execute(
        "INSERT INTO canvases(id,title,created_at,updated_at) VALUES(?,?,?,?)",
        (canvas_id, title, now, now),
    )
    return canvas_id


def find(database: sqlite3.Connection, canvas_id: str) -> Canvas | None:
    row = database.execute(
        "SELECT id,title,created_at,updated_at,draft,draft_errors,"
        "feedback,feedback_version,feedback_at FROM canvases WHERE id=?",
        (canvas_id,),
    ).fetchone()
    if row is None:
        return None
    errors = json.loads(row[5]) if row[5] else None
    saved_feedback = (
        Feedback(rating=row[6], version=row[7], at=row[8]) if row[6] in ("good", "bad") else None
    )
    return Canvas(
        row[0],
        row[1],
        row[2],
        row[3],
        row[4],
        errors,
        newest(database, canvas_id),
        feedback=saved_feedback,
    )


def newest(database: sqlite3.Connection, canvas_id: str) -> Version | None:
    row = database.execute(
        f"{_VERSION} WHERE canvas_id=? ORDER BY version DESC LIMIT 1", (canvas_id,)
    ).fetchone()
    return Version(*row) if row else None


def version(database: sqlite3.Connection, canvas_id: str, number: int) -> Version | None:
    row = database.execute(
        f"{_VERSION} WHERE canvas_id=? AND version=?", (canvas_id, number)
    ).fetchone()
    return Version(*row) if row else None


def versions(database: sqlite3.Connection, canvas_id: str) -> list[Version]:
    rows = database.execute(
        f"{_VERSION} WHERE canvas_id=? ORDER BY version ASC", (canvas_id,)
    ).fetchall()
    return [Version(*row) for row in rows]


def of_file(database: sqlite3.Connection, file_id: str) -> Version | None:
    row = database.execute(f"{_VERSION} WHERE file_id=?", (file_id,)).fetchone()
    return Version(*row) if row else None


def listed(database: sqlite3.Connection) -> list[Canvas]:
    """Only those with a version that compiled, the most recently changed first."""
    rows = database.execute(
        "SELECT c.id FROM canvases c WHERE EXISTS "
        "(SELECT 1 FROM canvas_versions v WHERE v.canvas_id=c.id) ORDER BY c.updated_at DESC"
    ).fetchall()
    return [found for (canvas_id,) in rows if (found := find(database, canvas_id))]


def moved(database: sqlite3.Connection, canvas_id: str, after: int) -> bool:
    """Whether the newest version is no longer `after` (0 for none yet)."""
    (last,) = database.execute(
        "SELECT COALESCE(MAX(version),0) FROM canvas_versions WHERE canvas_id=?", (canvas_id,)
    ).fetchone()
    return last != after


def add_version(
    database: sqlite3.Connection,
    canvas_id: str,
    *,
    source: str,
    module: str,
    file_id: str,
    title: str,
    now: float,
) -> Version:
    """A version that compiled, newest now; the draft goes."""
    with transaction(database):
        database.execute(
            "INSERT INTO canvas_versions SELECT ?,COALESCE(MAX(version),0)+1,?,?,?,? "
            "FROM canvas_versions WHERE canvas_id=?",
            (canvas_id, source, module, file_id, now, canvas_id),
        )
        database.execute(
            "UPDATE canvases SET title=?,updated_at=?,draft=NULL,draft_errors=NULL WHERE id=?",
            (title, now, canvas_id),
        )
    version = newest(database, canvas_id)
    assert version is not None
    return version


def keep_draft(
    database: sqlite3.Connection,
    canvas_id: str,
    source: str,
    errors: list[dict[str, Any]],
    now: float,
) -> None:
    database.execute(
        "UPDATE canvases SET draft=?,draft_errors=?,updated_at=? WHERE id=?",
        (source, json.dumps(errors), now, canvas_id),
    )


def set_feedback(
    database: sqlite3.Connection,
    canvas_id: str,
    *,
    rating: CanvasFeedback | None,
    version: int | None,
    now: float,
) -> None:
    """Record or clear the user's Good/Bad page rating on the given Canvas version."""
    if rating is None:
        database.execute(
            "UPDATE canvases SET feedback=NULL,feedback_version=NULL,feedback_at=NULL WHERE id=?",
            (canvas_id,),
        )
        return
    database.execute(
        "UPDATE canvases SET feedback=?,feedback_version=?,feedback_at=? WHERE id=?",
        (rating, version, now, canvas_id),
    )


@dataclass(frozen=True)
class LinkedRoutine:
    id: str
    name: str
    enabled: bool
    schedule: str | None
    last_run_at: float | None
    last_updated_at: float | None


@dataclass(frozen=True)
class LinkedCanvas:
    canvas_id: str
    file_id: str
    title: str
    last_updated_at: float | None


def _last_run_times(database: sqlite3.Connection, routine_ids: Sequence[str]) -> dict[str, float]:
    if not routine_ids:
        return {}
    marks = ",".join("?" * len(routine_ids))
    rows = database.execute(
        "SELECT r.routine_id, MAX(COALESCE(s.built_at, r.scheduled_at)) "
        "FROM routine_runs r LEFT JOIN routine_run_starts s ON s.task_id=r.task_id "
        f"WHERE r.routine_id IN ({marks}) AND r.task_id IS NOT NULL GROUP BY r.routine_id",
        tuple(routine_ids),
    ).fetchall()
    return {str(row[0]): float(row[1]) for row in rows if row[1] is not None}


def _max_time(current: float | None, candidate: float | None) -> float | None:
    if candidate is None:
        return current
    return candidate if current is None or candidate > current else current


def _pick_updated_by(
    by_id: dict[str, LinkedRoutine],
    version_author_id: str | None,
    slot_times: dict[str, float],
    *,
    version_created_at: float,
    latest: bool,
) -> LinkedRoutine | None:
    if not latest:
        return by_id.get(version_author_id) if version_author_id else None
    qualifying = [
        (at, by_id[rid].name, rid)
        for rid, at in slot_times.items()
        if rid in by_id
        and (at > version_created_at or (at == version_created_at and version_author_id is None))
    ]
    if qualifying:
        _, _, winner = max(qualifying)
        return by_id[winner]
    return by_id.get(version_author_id) if version_author_id else None


def routine_links(
    database: sqlite3.Connection,
    canvas_id: str,
    *,
    version_file_id: str,
    version_created_at: float,
    latest: bool = True,
) -> tuple[list[LinkedRoutine], LinkedRoutine | None]:
    """Non-deleted routines linked to `canvas_id` via versions or routine slots, and which
    routine produced the latest displayed update."""
    meta: dict[str, tuple[str, bool, str | None]] = {}
    updated: dict[str, float | None] = {}
    slot_times: dict[str, float] = {}
    version_author_id: str | None = None

    version_rows = database.execute(
        "WITH RECURSIVE ancestors(file_id,created_at,task_id) AS ("
        "SELECT cv.file_id,cv.created_at,pf.task_id FROM canvas_versions cv "
        "JOIN published_files pf ON pf.id=cv.file_id WHERE cv.canvas_id=? "
        "UNION ALL SELECT a.file_id,a.created_at,t.parent_id FROM ancestors a "
        "JOIN tasks t ON t.id=a.task_id WHERE t.parent_id IS NOT NULL"
        ") SELECT r.id,r.name,r.enabled,r.schedule,a.created_at,a.file_id FROM ancestors a "
        "JOIN routine_runs rr ON rr.task_id=a.task_id "
        "JOIN routines r ON r.id=rr.routine_id WHERE r.deleted=0",
        (canvas_id,),
    ).fetchall()
    for rid, name, enabled, schedule, created_at, file_id in version_rows:
        rid_str = str(rid)
        meta[rid_str] = (str(name), bool(enabled), str(schedule) if schedule is not None else None)
        updated[rid_str] = _max_time(updated.get(rid_str), float(created_at))
        if str(file_id) == version_file_id:
            version_author_id = rid_str

    slot_rows = database.execute(
        "SELECT r.id,r.name,r.enabled,r.schedule,csv.as_of FROM canvas_source_values csv "
        "JOIN routines r ON r.id=csv.routine_id "
        "WHERE csv.canvas_id=? AND csv.routine_id IS NOT NULL AND r.deleted=0",
        (canvas_id,),
    ).fetchall()
    for rid, name, enabled, schedule, as_of in slot_rows:
        rid_str = str(rid)
        meta[rid_str] = (str(name), bool(enabled), str(schedule) if schedule is not None else None)
        when = float(as_of) if as_of is not None and float(as_of) > 0 else None
        updated[rid_str] = _max_time(updated.get(rid_str), when)
        if when is not None:
            slot_times[rid_str] = max(slot_times.get(rid_str, 0.0), when)

    last_runs = _last_run_times(database, list(meta))
    by_id = {
        rid: LinkedRoutine(
            id=rid,
            name=name,
            enabled=enabled,
            schedule=schedule,
            last_run_at=last_runs.get(rid),
            last_updated_at=updated.get(rid),
        )
        for rid, (name, enabled, schedule) in meta.items()
    }
    ordered = sorted(
        by_id.values(),
        key=lambda item: (-(item.last_updated_at or 0.0), item.name, item.id),
    )
    updated_by = _pick_updated_by(
        by_id,
        version_author_id,
        slot_times,
        version_created_at=version_created_at,
        latest=latest,
    )
    return ordered, updated_by


def linked_by_routines(
    database: sqlite3.Connection, routine_ids: Sequence[str]
) -> dict[str, list[LinkedCanvas]]:
    """Current Canvases each routine in `routine_ids` wrote or updated via live slots."""
    if not routine_ids:
        return {}
    marks = ",".join("?" * len(routine_ids))
    ids = tuple(routine_ids)
    pairs: dict[tuple[str, str], float | None] = {}

    version_rows = database.execute(
        "WITH RECURSIVE work(routine_id,task_id) AS ("
        f"SELECT rr.routine_id,rr.task_id FROM routine_runs rr WHERE rr.routine_id IN ({marks}) "
        "AND rr.task_id IS NOT NULL UNION ALL "
        "SELECT w.routine_id,t.id FROM work w JOIN tasks t ON t.parent_id=w.task_id"
        ") SELECT w.routine_id,cv.canvas_id,MAX(cv.created_at) FROM work w "
        "JOIN published_files pf ON pf.task_id=w.task_id "
        "JOIN canvas_versions cv ON cv.file_id=pf.id GROUP BY w.routine_id,cv.canvas_id",
        ids,
    ).fetchall()
    for rid, cid, at in version_rows:
        key = (str(rid), str(cid))
        pairs[key] = _max_time(pairs.get(key), float(at) if at is not None else None)

    slot_rows = database.execute(
        "SELECT routine_id,canvas_id,MAX(CASE WHEN as_of>0 THEN as_of END) "
        f"FROM canvas_source_values WHERE routine_id IN ({marks}) GROUP BY routine_id,canvas_id",
        ids,
    ).fetchall()
    for rid, cid, at in slot_rows:
        key = (str(rid), str(cid))
        pairs[key] = _max_time(pairs.get(key), float(at) if at is not None else None)

    if not pairs:
        return {}
    canvas_ids = sorted({cid for _, cid in pairs})
    c_marks = ",".join("?" * len(canvas_ids))
    current_rows = database.execute(
        "SELECT c.id,v.file_id,c.title FROM canvases c "
        "JOIN canvas_versions v ON v.canvas_id=c.id "
        f"WHERE c.id IN ({c_marks}) AND v.version=("
        "SELECT MAX(v2.version) FROM canvas_versions v2 WHERE v2.canvas_id=c.id)",
        tuple(canvas_ids),
    ).fetchall()
    current = {str(cid): (str(fid), str(title)) for cid, fid, title in current_rows}

    grouped: dict[str, list[LinkedCanvas]] = {}
    for (rid, cid), at in pairs.items():
        if cid not in current:
            continue
        file_id, title = current[cid]
        grouped.setdefault(rid, []).append(
            LinkedCanvas(canvas_id=cid, file_id=file_id, title=title, last_updated_at=at)
        )
    for items in grouped.values():
        items.sort(key=lambda item: (-(item.last_updated_at or 0.0), item.title, item.canvas_id))
    return grouped


_VERSION = "SELECT canvas_id,version,source,module,file_id,created_at FROM canvas_versions"
