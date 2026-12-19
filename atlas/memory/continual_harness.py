"""Continual harness state (`memories/HARNESS_STATE.json`), two-phase CAS refinement ledger,
snapshot rollback, IDF-weighted digest rendering, and Forget integration."""

from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import secrets
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, Required, TypedDict, Unpack, cast, get_args

from atlas import paths
from atlas.memory.credentials import holds_a_credential
from atlas.memory.files import file_lock, read_raw, write_file
from atlas.memory.threats import MAX_SCAN_CHARS, first_threat_message, scan_for_threats

logger = logging.getLogger(__name__)

EntryKind = Literal["harness_note", "voice_rule", "skill_overlay", "skill_trigger"]
EntryScope = Literal["candidate", "global", "archived"]
EditAction = Literal["create", "update", "delete", "promote", "archive"]
LedgerStatus = Literal["pending_eval", "confirmed", "rejected", "rolled_back", "pruned"]

ENTRY_KINDS: tuple[EntryKind, ...] = get_args(EntryKind)
ENTRY_SCOPES: tuple[EntryScope, ...] = get_args(EntryScope)
EDIT_ACTIONS: tuple[EditAction, ...] = get_args(EditAction)
LEDGER_STATUSES: tuple[LedgerStatus, ...] = get_args(LedgerStatus)

MAX_ACTIVE_PER_KIND = 64
MAX_TITLE_CHARS = 160
MAX_CONTENT_CHARS = 1_200
MAX_TARGET_CHARS = 120

_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,63}$")
_TOKEN_RE = re.compile(r"[a-z0-9]{2,}")
_STOPWORDS = frozenset(
    ("the", "and", "for", "with", "that", "this", "from", "when", "into", "your", "have", "will")
)
_DIGEST_HEADER = (
    "<learned_harness_notes>\n"
    "Learned operational notes from prior refinements. These notes are strictly subordinate to "
    "the user's explicit rules, preferences, and system instructions."
)
_DIGEST_FOOTER = "</learned_harness_notes>"
_LEDGER_COLS = (
    "id, trigger, summary, rationale, expected_outcome, baseline_metric, "
    "status, scope, edits_json, rollback_of, created_at, evaluated_at"
)
_INSERT_LEDGER_SQL = (
    f"INSERT INTO refinement_ledger ({_LEDGER_COLS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
)
_UPDATE_STATUS_SQL = "UPDATE refinement_ledger SET status = ?, evaluated_at = ? WHERE id = ?"


@dataclass(frozen=True)
class HarnessEntry:
    """One learned harness entry stored in `HARNESS_STATE.json`."""

    kind: EntryKind
    id: str
    title: str
    content: str
    scope: EntryScope = "candidate"
    target: str = ""
    version: int = 1
    updated_at: float = 0.0
    refinement_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> HarnessEntry:
        kind = str(data["kind"])
        scope = str(data.get("scope", "candidate"))
        entry_id = str(data["id"])
        if kind not in ENTRY_KINDS:
            raise ValueError(f"Unknown harness entry kind: {kind!r}")
        if scope not in ENTRY_SCOPES:
            raise ValueError(f"Unknown harness entry scope: {scope!r}")
        if not entry_id:
            raise ValueError("Harness entry id cannot be empty")
        return cls(
            kind,
            entry_id,
            str(data.get("title", "")),
            str(data.get("content", "")),
            scope,
            str(data.get("target", "")),
            int(data.get("version", 1)),
            float(data.get("updated_at", 0.0)),
            str(data.get("refinement_id", "")),
        )


def _empty_entries() -> dict[EntryKind, dict[str, HarnessEntry]]:
    return {kind: {} for kind in ENTRY_KINDS}


@dataclass(frozen=True)
class HarnessState:
    """Full on-disk state of continual harness entries grouped by kind."""

    entries: dict[EntryKind, dict[str, HarnessEntry]] = field(default_factory=_empty_entries)

    def __post_init__(self) -> None:
        object.__setattr__(self, "entries", {k: dict(self.entries.get(k, {})) for k in ENTRY_KINDS})

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": 1,
            "entries": {
                kind: {eid: e.to_dict() for eid, e in sorted(self.entries[kind].items())}
                for kind in ENTRY_KINDS
            },
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> HarnessState:
        raw_entries = data.get("entries")
        if raw_entries is None:
            return cls()
        if not isinstance(raw_entries, dict):
            raise ValueError("HARNESS_STATE.json entries must be an object")
        parsed = _empty_entries()
        for kind in ENTRY_KINDS:
            bucket = cast(dict[str, Any], raw_entries).get(kind)
            if bucket is None:
                continue
            if not isinstance(bucket, dict):
                raise ValueError(f"HARNESS_STATE.json bucket {kind!r} must be an object")
            for eid, raw_item in cast(dict[str, Any], bucket).items():
                if not isinstance(raw_item, dict):
                    raise ValueError(f"HARNESS_STATE.json entry {eid!r} must be an object")
                entry = HarnessEntry.from_dict({"kind": kind, "id": str(eid), **raw_item})
                parsed[kind][entry.id] = entry
        return cls(entries=parsed)

    def versions(self) -> dict[str, int]:
        return {
            f"{kind}:{eid}": e.version
            for kind in ENTRY_KINDS
            for eid, e in sorted(self.entries[kind].items())
        }

    def fingerprint(self) -> str:
        active = {
            kind: {
                eid: [e.title, e.content, e.scope, e.target, e.version]
                for eid, e in sorted(self.entries[kind].items())
                if e.scope != "archived"
            }
            for kind in ENTRY_KINDS
        }
        raw = json.dumps(active, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class HarnessEdit:
    """One proposed mutation to continual harness state."""

    action: EditAction
    kind: EntryKind
    id: str
    title: str = ""
    content: str = ""
    scope: EntryScope = "candidate"
    target: str = ""


@dataclass(frozen=True)
class EditOutcome:
    """Per-edit result with exact before/after snapshots for ledger audit and rollback."""

    edit: HarnessEdit
    applied: bool
    error: str | None = None
    before: dict[str, Any] | None = None
    after: dict[str, Any] | None = None


@dataclass(frozen=True)
class CommitResult:
    """Result of committing or rolling back a refinement batch."""

    id: str
    applied_count: int
    edits: tuple[EditOutcome, ...]
    status: LedgerStatus
    fingerprint: str


@dataclass(frozen=True)
class RefinementRecord:
    """One row from the SQLite `refinement_ledger` table."""

    id: str
    trigger: str
    summary: str
    rationale: str
    expected_outcome: str
    baseline_metric: float | None
    status: LedgerStatus
    scope: str
    edits: tuple[dict[str, Any], ...]
    rollback_of: str | None
    created_at: float
    evaluated_at: float | None
    applied_count: int


class _CommitOptions(TypedDict, total=False):
    """Typed keyword arguments accepted by `commit_refinement`."""

    trigger: Required[str]
    rationale: Required[str]
    expected_outcome: Required[str]
    edits: Required[Sequence[HarnessEdit]]
    now: Required[float]
    baseline_versions: dict[str, int] | None
    baseline_metric: float | None
    summary: str
    kept_out: Callable[[Sequence[str]], str | None] | None
    forgotten: Callable[[str], bool] | None


@dataclass(frozen=True)
class _CommitContext:
    refinement_id: str
    baseline_versions: dict[str, int] | None
    kept_out: Callable[[Sequence[str]], str | None] | None
    forgotten: Callable[[str], bool] | None
    now: float


def _ok(
    edit: HarnessEdit, before: dict[str, Any] | None, after: dict[str, Any] | None
) -> EditOutcome:
    return EditOutcome(edit=edit, applied=True, before=before, after=after)


def _fail(edit: HarnessEdit, error: str) -> EditOutcome:
    return EditOutcome(edit=edit, applied=False, error=error)


def state_path() -> Path:
    """Path to `memories/HARNESS_STATE.json` for the active profile."""
    return paths.memories_dir() / "HARNESS_STATE.json"


def _parse_state(raw: str) -> HarnessState:
    if not raw.strip():
        return HarnessState()
    try:
        loaded: object = json.loads(raw)
        if not isinstance(loaded, dict):
            raise ValueError("root must be a JSON object")
        return HarnessState.from_dict(cast(dict[str, Any], loaded))
    except (KeyError, TypeError, ValueError) as error:
        raise RuntimeError(f"HARNESS_STATE.json is corrupt: {error}") from error


def load_state() -> HarnessState:
    """Load `HARNESS_STATE.json`; returns an empty state when missing, raises on corrupt data."""
    if (raw := read_raw(state_path())) is None:
        raise RuntimeError("HARNESS_STATE.json can't be read.")
    return _parse_state(raw)


def _save_state_unlocked(state: HarnessState) -> None:
    text = json.dumps(state.to_dict(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    write_file(state_path(), text)
    _invalidate_digest_cache()


def _instruction_problem(content: str) -> str | None:
    # Mirrors `atlas.instruction_security.instruction_problem` without importing it (avoids cycle).
    if len(content) > MAX_SCAN_CHARS:
        return "Security scan incomplete: instruction text exceeds the scan limit."
    hits = [code for code in scan_for_threats(content, scope="strict") if code != "send_to_url"]
    return f"Instructions blocked by security scan: {', '.join(hits)}." if hits else None


def _bounds_error(title: str, content: str, target: str) -> str | None:
    checks = (
        (not title, "Entry title cannot be empty."),
        (not content, "Entry content cannot be empty."),
        (len(title) > MAX_TITLE_CHARS, f"Entry title exceeds {MAX_TITLE_CHARS} chars."),
        (len(content) > MAX_CONTENT_CHARS, f"Entry content exceeds {MAX_CONTENT_CHARS} chars."),
        (len(target) > MAX_TARGET_CHARS, f"Entry target exceeds {MAX_TARGET_CHARS} chars."),
    )
    return next((msg for failed, msg in checks if failed), None)


def _policy_error(title: str, content: str, target: str, ctx: _CommitContext) -> str | None:
    combined = f"{title}\n{content}\n{target}"
    if (threat := first_threat_message(combined, scope="memory")) is not None:
        return threat
    if (problem := _instruction_problem(combined)) is not None:
        return problem
    if holds_a_credential(title) or holds_a_credential(content) or holds_a_credential(target):
        return "Blocked: harness entry must not contain credentials."
    if ctx.kept_out is not None and (refusal := ctx.kept_out([title, content, target])) is not None:
        return f"Blocked by Vault policy: {refusal}"
    if ctx.forgotten is not None and ctx.forgotten(f"{title} {content} {target}"):
        return "Blocked: topic was forgotten by the user."
    return None


def _precondition_error(
    edit: HarnessEdit, existing: HarnessEntry | None, ctx: _CommitContext
) -> str | None:
    key, cur_ver = f"{edit.kind}:{edit.id}", existing.version if existing is not None else 0
    cas_stale = bool(
        ctx.baseline_versions is not None
        and key in ctx.baseline_versions
        and ctx.baseline_versions[key] != cur_ver
    )
    bad_id = not edit.id or not _ID_PATTERN.match(edit.id)
    checks = (
        (edit.action not in EDIT_ACTIONS, f"Unknown edit action: {edit.action!r}"),
        (edit.kind not in ENTRY_KINDS, f"Unknown entry kind: {edit.kind!r}"),
        (edit.scope not in ENTRY_SCOPES, f"Unknown entry scope: {edit.scope!r}"),
        (bad_id, "Invalid entry id: must match ^[a-z0-9][a-z0-9_.-]{0,63}$"),
        (cas_stale, "CAS conflict: entry changed since plan was built"),
        (edit.action == "create" and existing is not None, "CAS conflict: entry already exists"),
        (edit.action != "create" and existing is None, "entry not found"),
    )
    return next((msg for failed, msg in checks if failed), None)


def _active_cap_error(
    bucket: dict[str, HarnessEntry], kind: EntryKind, *, activating: bool
) -> str | None:
    count = sum(1 for e in bucket.values() if e.scope != "archived")
    if activating and count >= MAX_ACTIVE_PER_KIND:
        return f"Active entry limit ({MAX_ACTIVE_PER_KIND}) reached for {kind}."
    return None


def _apply_write_edit(
    bucket: dict[str, HarnessEntry],
    existing: HarnessEntry | None,
    edit: HarnessEdit,
    ctx: _CommitContext,
) -> EditOutcome:
    title, content, target = edit.title.strip(), edit.content.strip(), edit.target.strip()
    if edit.action == "update" and not target and existing is not None:
        target = existing.target
    activating = edit.scope != "archived" and (existing is None or existing.scope == "archived")
    err = (
        _bounds_error(title, content, target)
        or _policy_error(title, content, target, ctx)
        or _active_cap_error(bucket, edit.kind, activating=activating)
    )
    if err is not None:
        return _fail(edit, err)
    after = HarnessEntry(
        edit.kind,
        edit.id,
        title,
        content,
        edit.scope,
        target,
        (existing.version if existing is not None else 0) + 1,
        ctx.now,
        ctx.refinement_id,
    )
    bucket[edit.id] = after
    return _ok(edit, existing.to_dict() if existing is not None else None, after.to_dict())


def _apply_transition_edit(
    bucket: dict[str, HarnessEntry],
    existing: HarnessEntry,
    edit: HarnessEdit,
    ctx: _CommitContext,
) -> EditOutcome:
    if edit.action == "delete":
        del bucket[edit.id]
        return _ok(edit, existing.to_dict(), None)
    next_scope: EntryScope = "global" if edit.action == "promote" else "archived"
    if edit.action == "promote":
        err = (
            _bounds_error(existing.title, existing.content, existing.target)
            or _policy_error(existing.title, existing.content, existing.target, ctx)
            or _active_cap_error(bucket, edit.kind, activating=existing.scope == "archived")
        )
        if err is not None:
            return _fail(edit, err)
    updated = replace(
        existing,
        scope=next_scope,
        version=existing.version + 1,
        updated_at=ctx.now,
        refinement_id=ctx.refinement_id,
    )
    bucket[edit.id] = updated
    return _ok(edit, existing.to_dict(), updated.to_dict())


def _apply_one_edit(
    working: dict[EntryKind, dict[str, HarnessEntry]], edit: HarnessEdit, ctx: _CommitContext
) -> EditOutcome:
    bucket = working.get(edit.kind)
    existing = bucket.get(edit.id) if bucket is not None else None
    if (err := _precondition_error(edit, existing, ctx)) is not None:
        return _fail(edit, err)
    assert bucket is not None
    if edit.action in ("create", "update"):
        return _apply_write_edit(bucket, existing, edit, ctx)
    assert existing is not None
    return _apply_transition_edit(bucket, existing, edit, ctx)


def _serialize_outcomes(outcomes: Sequence[EditOutcome]) -> str:
    rows = [
        {k: v for k, v in {**asdict(o.edit), **asdict(o)}.items() if k != "edit"} for o in outcomes
    ]
    return json.dumps(rows, ensure_ascii=False)


def _ledger_status_and_scope(outcomes: Sequence[EditOutcome]) -> tuple[LedgerStatus, str]:
    applied = [o for o in outcomes if o.applied]
    if not applied:
        return "rejected", "none"
    if any(o.after and o.after.get("scope") == "candidate" for o in applied):
        return "pending_eval", "candidate"
    if any(o.after and o.after.get("scope") == "global" for o in applied):
        return "confirmed", "global"
    return "confirmed", "archived"


def _persist_ledger(
    database: sqlite3.Connection,
    *,
    states: tuple[HarnessState, HarnessState],
    applied: int,
    values: tuple[object, ...],
    rolled_back: tuple[str, float] | None = None,
) -> None:
    before, new_state = states
    had_file = state_path().exists()
    if applied > 0:
        _save_state_unlocked(new_state)
    try:
        with database:
            if rolled_back is not None:
                database.execute(
                    _UPDATE_STATUS_SQL, ("rolled_back", rolled_back[1], rolled_back[0])
                )
            database.execute(_INSERT_LEDGER_SQL, values)
    except sqlite3.Error:
        if applied > 0:
            _save_state_unlocked(before) if had_file else state_path().unlink(missing_ok=True)
            _invalidate_digest_cache()
        raise


def _parse_edits_json(raw: str) -> tuple[dict[str, Any], ...]:
    parsed: object = json.loads(raw)
    if not isinstance(parsed, list):
        raise RuntimeError("Corrupt edits_json in refinement_ledger")
    return tuple(
        cast(dict[str, Any], item) for item in cast(list[object], parsed) if isinstance(item, dict)
    )


def _copy_entries(state: HarnessState) -> dict[EntryKind, dict[str, HarnessEntry]]:
    return {k: dict(state.entries[k]) for k in ENTRY_KINDS}


def commit_refinement(
    database: sqlite3.Connection, **kwargs: Unpack[_CommitOptions]
) -> CommitResult:
    """Validate and apply refinement edits via two-phase CAS, persisting state and ledger."""
    trigger, rationale, expected = (
        kwargs["trigger"],
        kwargs["rationale"],
        kwargs["expected_outcome"],
    )
    edits, now, ref_id = kwargs["edits"], kwargs["now"], f"ref_{secrets.token_hex(8)}"
    ctx = _CommitContext(
        ref_id,
        kwargs.get("baseline_versions"),
        kwargs.get("kept_out"),
        kwargs.get("forgotten"),
        now,
    )
    with file_lock(state_path()):
        before = load_state()
        working = _copy_entries(before)
        outcomes = tuple(_apply_one_edit(working, edit, ctx) for edit in edits)
        applied = sum(1 for o in outcomes if o.applied)
        status, scope = _ledger_status_and_scope(outcomes)
        new_state = HarnessState(entries=working) if applied > 0 else before
        summary = kwargs.get("summary", "").strip() or rationale.strip()[:200] or trigger
        ev_at = None if status == "pending_eval" else now
        values = (
            ref_id,
            trigger,
            summary,
            rationale,
            expected,
            kwargs.get("baseline_metric"),
            status,
            scope,
            _serialize_outcomes(outcomes),
            None,
            now,
            ev_at,
        )
        _persist_ledger(database, states=(before, new_state), applied=applied, values=values)
        return CommitResult(ref_id, applied, outcomes, status, new_state.fingerprint())


def _restore_entry(
    working: dict[EntryKind, dict[str, HarnessEntry]],
    item: dict[str, Any],
    *,
    rollback_id: str,
    now: float,
) -> EditOutcome:
    kind_raw, entry_id = str(item.get("kind", "")), str(item.get("id", ""))
    if kind_raw not in ENTRY_KINDS or not entry_id:
        return _fail(HarnessEdit("delete", "harness_note", entry_id or "invalid"), "invalid edit")
    bucket = working[kind_raw]
    current = bucket.get(entry_id)
    cur_dict = current.to_dict() if current is not None else None
    before = item.get("before")
    if before is None:
        edit = HarnessEdit("delete", kind_raw, entry_id)
        if current is None:
            return _fail(edit, "entry already absent")
        del bucket[entry_id]
        return _ok(edit, cur_dict, None)
    if not isinstance(before, dict):
        return _fail(HarnessEdit("update", kind_raw, entry_id), "corrupt snapshot")
    snap = HarnessEntry.from_dict(cast(dict[str, Any], before))
    restored = replace(
        snap,
        kind=kind_raw,
        id=entry_id,
        version=(current.version if current is not None else snap.version) + 1,
        updated_at=now,
        refinement_id=rollback_id,
    )
    bucket[entry_id] = restored
    act: EditAction = "update" if current is not None else "create"
    edit = HarnessEdit(
        act, kind_raw, entry_id, restored.title, restored.content, restored.scope, restored.target
    )
    return _ok(edit, cur_dict, restored.to_dict())


def rollback_refinement(
    database: sqlite3.Connection, refinement_id: str, *, reason: str, now: float
) -> CommitResult:
    """Restore every applied edit of `refinement_id` in reverse order to its `before` snapshot."""
    rb_id = f"rbk_{secrets.token_hex(8)}"
    with file_lock(state_path()):
        row = database.execute(
            "SELECT id, status, edits_json FROM refinement_ledger WHERE id = ?", (refinement_id,)
        ).fetchone()
        if row is None:
            raise ValueError(f"Refinement not found: {refinement_id}")
        before = load_state()
        if str(row[1]) == "rolled_back":
            return CommitResult(refinement_id, 0, (), "rolled_back", before.fingerprint())
        applied_items = [item for item in _parse_edits_json(str(row[2])) if item.get("applied")]
        working = _copy_entries(before)
        outcomes = tuple(
            _restore_entry(working, item, rollback_id=rb_id, now=now)
            for item in reversed(applied_items)
        )
        applied = sum(1 for o in outcomes if o.applied)
        new_state = HarnessState(entries=working) if applied > 0 else before
        values = (
            rb_id,
            "rollback",
            f"Rollback {refinement_id}: {reason.strip()}"[:200],
            reason,
            f"Restore harness state prior to {refinement_id}",
            None,
            "rolled_back",
            "rollback",
            _serialize_outcomes(outcomes),
            refinement_id,
            now,
            now,
        )
        _persist_ledger(
            database,
            states=(before, new_state),
            applied=applied,
            values=values,
            rolled_back=(refinement_id, now),
        )
        return CommitResult(rb_id, applied, outcomes, "rolled_back", new_state.fingerprint())


def _row_to_record(row: tuple[Any, ...]) -> RefinementRecord:
    edits = _parse_edits_json(str(row[8]))
    raw_status = str(row[6])
    typed: LedgerStatus = raw_status if raw_status in LEDGER_STATUSES else "rejected"
    metric = float(row[5]) if row[5] is not None else None
    rb_of = str(row[9]) if row[9] is not None else None
    ev_at = float(row[11]) if row[11] is not None else None
    applied = sum(1 for item in edits if item.get("applied"))
    s0, s1, s2, s3, s4 = (str(row[i]) for i in range(5))
    return RefinementRecord(
        s0, s1, s2, s3, s4, metric, typed, str(row[7]), edits, rb_of, float(row[10]), ev_at, applied
    )


def list_refinements(
    database: sqlite3.Connection, *, limit: int = 20, status: str | None = None
) -> list[RefinementRecord]:
    """List recent ledger rows, newest first, optionally filtered by `status`."""
    if limit <= 0:
        return []
    where = "WHERE status = ? " if status is not None else ""
    params: tuple[object, ...] = (status, limit) if status is not None else (limit,)
    rows = database.execute(
        f"SELECT {_LEDGER_COLS} FROM refinement_ledger {where}"
        "ORDER BY created_at DESC, rowid DESC LIMIT ?",
        params,
    ).fetchall()
    return [_row_to_record(tuple(row)) for row in rows]


def mark_evaluated(
    database: sqlite3.Connection, refinement_id: str, *, status: str, now: float
) -> None:
    """Update a refinement's evaluation status and timestamp in `refinement_ledger`."""
    if status not in LEDGER_STATUSES:
        raise ValueError(f"Unknown refinement status: {status!r}")
    with database:
        database.execute(_UPDATE_STATUS_SQL, (status, now, refinement_id))


_EMPTY_FP = HarnessState().fingerprint()
type _StatKey = tuple[int, int, int, int, int]


def _invalidate_digest_cache() -> None:
    _state_cached.cache_clear()
    _render_cached.cache_clear()


def _tokens(text: str) -> set[str]:
    raw = _TOKEN_RE.findall(text.casefold())
    return {token for token in raw if token not in _STOPWORDS} or set(raw)


def _rank_entries(
    active: Sequence[HarnessEntry], *, query: str, target_prefix: str
) -> list[HarnessEntry]:
    doc_toks = [_tokens(f"{e.title} {e.content} {e.target} {e.kind}") for e in active]
    title_toks = [_tokens(e.title) for e in active]
    df: dict[str, int] = {}
    for toks in doc_toks:
        for tok in toks:
            df[tok] = df.get(tok, 0) + 1
    n_docs, q_toks, prefix = len(active), _tokens(query), target_prefix.strip().casefold()

    def _idf(tok: str) -> float:
        return math.log((n_docs + 1.0) / (df.get(tok, 0) + 1.0)) + 1.0

    def _key(pair: tuple[HarnessEntry, set[str], set[str]]) -> tuple[float, int, float, str]:
        e, d_toks, t_toks = pair
        t_cf, is_global = e.target.casefold(), int(e.scope == "global")
        boost = (
            2.0 if prefix and t_cf.startswith(prefix) else 0.5 * bool(prefix and t_cf == "global")
        )
        ov = sum(_idf(t) for t in q_toks & d_toks) + 0.35 * sum(_idf(t) for t in q_toks & t_toks)
        score = (ov + boost) * (1.15 if is_global else 1.0) if q_toks else boost
        return (score, is_global, e.updated_at, e.id)

    pairs = zip(active, doc_toks, title_toks, strict=True)
    return [e for e, _, _ in sorted(pairs, key=_key, reverse=True)]


@lru_cache(maxsize=4)
def _state_cached(_path: str, _stat: _StatKey) -> tuple[str, tuple[HarnessEntry, ...]]:
    st = load_state()
    return st.fingerprint(), tuple(
        e for k in ENTRY_KINDS for e in st.entries[k].values() if e.scope != "archived"
    )


@lru_cache(maxsize=64)
def _render_cached(
    file_key: tuple[str, _StatKey], query: str, target_prefix: str, max_entries: int, max_chars: int
) -> tuple[str, str]:
    fp, active = _state_cached(*file_key)
    used, lines = len(_DIGEST_HEADER) + len(_DIGEST_FOOTER) + 2, list[str]()
    if not active or max_entries <= 0 or max_chars <= used:
        return "", fp
    for entry in _rank_entries(active, query=query, target_prefix=target_prefix):
        if len(lines) >= max_entries:
            break
        tag = f" [{entry.target}]" if entry.target else ""
        line = f"- ({entry.kind}, {entry.scope}{tag}) {entry.title}: {entry.content}"
        extra = len(line) + int(bool(lines))
        if used + extra <= max_chars:
            lines.append(line)
            used += extra
        elif not lines and (rem := max_chars - used) >= 24:
            lines.append(line[: rem - 1].rstrip() + "…")
            break
        elif max_chars - used - int(bool(lines)) < 40:
            break
    if not lines:
        return "", fp
    return f"{_DIGEST_HEADER}\n" + "\n".join(lines) + f"\n{_DIGEST_FOOTER}", fp


def render_digest(
    *,
    query: str = "",
    target_prefix: str = "",
    max_entries: int = 8,
    max_chars: int = 2_400,
    now: float | None = None,
) -> tuple[str, str]:
    """Render an IDF-ranked, bounded `<learned_harness_notes>` digest and state fingerprint."""
    _ = now
    path = state_path()
    try:
        st = path.stat()
        stat_key: _StatKey = (st.st_mtime_ns, st.st_ctime_ns, st.st_size, st.st_ino, st.st_mode)
        return _render_cached((str(path), stat_key), query, target_prefix, max_entries, max_chars)
    except FileNotFoundError:
        return "", _EMPTY_FP
    except (OSError, RuntimeError) as error:
        logger.warning("Skipping HARNESS_STATE.json digest: %s", error)
        return "", _EMPTY_FP


def _entry_matches(entry: HarnessEntry, predicate: Callable[[str], bool]) -> bool:
    texts = (entry.title, entry.content, entry.target, f"{entry.title}: {entry.content}")
    return any(predicate(text) for text in texts if text.strip())


def holding(predicate: Callable[[str], bool]) -> bool:
    """Whether `HARNESS_STATE.json` holds a match, or can't be read/parsed (fail-closed)."""
    with file_lock(state_path()):
        try:
            state = load_state()
        except RuntimeError:
            return True
        return any(
            _entry_matches(e, predicate) for k in ENTRY_KINDS for e in state.entries[k].values()
        )


def forget_holding(predicate: Callable[[str], bool], *, now: float) -> int:
    """Remove every entry in `HARNESS_STATE.json` matching `predicate`. Returns count removed."""
    _ = now
    path = state_path()
    with file_lock(path):
        state = load_state()
        kept: dict[EntryKind, dict[str, HarnessEntry]] = {
            k: {eid: e for eid, e in state.entries[k].items() if not _entry_matches(e, predicate)}
            for k in ENTRY_KINDS
        }
        removed = sum(len(state.entries[k]) - len(kept[k]) for k in ENTRY_KINDS)
        if removed:
            if any(kept.values()):
                _save_state_unlocked(HarnessState(entries=kept))
            else:
                path.unlink(missing_ok=True)
                _invalidate_digest_cache()
        return removed


def forget_all() -> bool:
    """Delete `HARNESS_STATE.json` for Forget everything. Returns True when it held any entry."""
    path = state_path()
    with file_lock(path):
        raw = read_raw(path)
        if raw is None:
            raise RuntimeError("HARNESS_STATE.json can't be read, so it wasn't emptied.")
        try:
            had = bool(raw.strip()) and any(_parse_state(raw).entries[k] for k in ENTRY_KINDS)
        except RuntimeError:
            had = True
        path.unlink(missing_ok=True)
        _invalidate_digest_cache()
        return had
