"""Routine resilience: pre-flight checks, source backoff/isolation, cursors, and self-retirement."""

import re
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from atlas.apps import APPS
from atlas.native_connectors import NATIVE_CONNECTORS
from atlas.store import connections, routine_states, routines
from atlas.store.db import transaction

type SourceOutcome = Literal["ok", "transient", "blocked", "auth_failed"]
type PreflightIssueKind = Literal[
    "missing_connector",
    "reconnect_required",
    "local_device_offline",
    "warning",
]
type HealthStatus = Literal[
    "healthy",
    "backoff",
    "isolated",
    "paused_recommended",
    "needs_reconnect",
]
type StaleReason = Literal["zero_runs", "unfinished_setup"]

AUTO_PAUSE_BLOCK_THRESHOLD = 5
AUTO_PAUSE_NOTICE = (
    "Website blocked this routine 5 times in a row. Paused to avoid lockouts; resume when ready."
)
AUTH_NOTICE_COOLDOWN_SECONDS = 86400.0
DEFAULT_DEAD_MAN_WINDOW_SECONDS = 86400.0
BASE_BACKOFF_SECONDS = 60.0
MAX_BACKOFF_SECONDS = 3600.0

_LOCAL_SOURCE_PREFIXES = ("device.",)
_LOCAL_SOURCE_KEYS = frozenset(
    {
        "imessage",
        "apple_notes",
        "apple_mail",
        "obsidian",
        "local_mac",
        "mac_files",
        "local_files",
    }
)
_LOCAL_PHRASES = (
    "imessage",
    "apple notes",
    "apple mail",
    "mail.app",
    "obsidian",
    "my mac",
    "local mac",
    "local files",
    "finder",
)

_SOURCE_PREFIX_TO_PROVIDER: dict[str, str] = {
    "linear": "linear",
    "slack": "slack",
    "google": "google",
    "gmail": "google",
    "gcal": "google",
    "gdrive": "google",
    "graph": "microsoft",
    "microsoft": "microsoft",
    "outlook": "microsoft",
    "teams": "microsoft",
    "github": "github",
    "notion": "notion",
    "hubspot": "hubspot",
    "salesforce": "salesforce",
    "stripe": "stripe",
    "jira": "jira",
    "asana": "asana",
    "airtable": "airtable",
    "zendesk": "zendesk",
    "intercom": "intercom",
    "shopify": "shopify",
    "quickbooks": "quickbooks",
    "xero": "xero",
    "reddit": "reddit",
    "discord": "discord",
    "figma": "figma",
    "gitlab": "gitlab",
    "sentry": "sentry",
    "datadog": "datadog",
    "pipedrive": "pipedrive",
    "apollo": "apollo",
    "attio": "attio",
    "calendly": "calendly",
    "confluence": "confluence",
    "monday": "monday",
    "clickup": "clickup",
    "trello": "trello",
    "twilio": "twilio",
    "whatsapp": "whatsapp",
    "zoom": "zoom",
    "zoho": "zoho",
}

_INSTRUCTION_ALIASES: tuple[tuple[str, str], ...] = (
    ("gmail", "google"),
    ("google calendar", "google"),
    ("google drive", "google"),
    ("google docs", "google"),
    ("google sheets", "google"),
    ("google chat", "google"),
    ("google meet", "google"),
    ("outlook", "microsoft"),
    ("microsoft 365", "microsoft"),
    ("microsoft teams", "microsoft"),
    ("onedrive", "microsoft"),
    ("slack", "slack"),
    ("github", "github"),
    ("linear", "linear"),
    ("notion", "notion"),
    ("hubspot", "hubspot"),
    ("salesforce", "salesforce"),
    ("stripe", "stripe"),
    ("jira", "jira"),
    ("asana", "asana"),
    ("airtable", "airtable"),
    ("zendesk", "zendesk"),
    ("intercom", "intercom"),
    ("shopify", "shopify"),
    ("quickbooks", "quickbooks"),
    ("xero", "xero"),
    ("reddit", "reddit"),
    ("discord", "discord"),
    ("figma", "figma"),
    ("gitlab", "gitlab"),
    ("sentry", "sentry"),
    ("datadog", "datadog"),
    ("pipedrive", "pipedrive"),
    ("apollo", "apollo"),
    ("attio", "attio"),
    ("calendly", "calendly"),
    ("confluence", "confluence"),
    ("clickup", "clickup"),
    ("trello", "trello"),
    ("twilio", "twilio"),
    ("whatsapp", "whatsapp"),
    ("zoom", "zoom"),
    ("zoho", "zoho"),
)

_AMBIGUOUS_APP_NAMES = frozenset(
    {
        "box",
        "close",
        "copper",
        "front",
        "gong",
        "grain",
        "loom",
        "plain",
        "pitch",
        "square",
        "wave",
        "wise",
        "monday",
    }
)


@dataclass(frozen=True)
class PreflightIssue:
    """One connector or local-device gap detected before saving or running a routine."""

    kind: PreflightIssueKind
    connector_id: str
    label: str
    message: str


@dataclass(frozen=True)
class PreflightReport:
    """Summary of connector readiness and local-device warnings for a routine draft."""

    ready: bool
    missing_connectors: tuple[str, ...]
    needs_local_device: bool
    issues: tuple[PreflightIssue, ...]
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class SourceOutcomeEvent:
    """Observed outcome for one source during a routine run."""

    outcome: SourceOutcome
    now: float
    status_code: int | None = None
    error: str | None = None


@dataclass(frozen=True)
class SourceOutcomeResult:
    """Persisted health state and recommended action after recording one source outcome."""

    routine_id: str
    source_key: str
    status: HealthStatus
    consecutive_blocks: int
    consecutive_transient: int
    backoff_until: float | None
    auto_pause_recommended: bool
    pause_notice: str | None
    needs_reconnect: bool
    should_notify_reconnect: bool


@dataclass(frozen=True)
class SourceHealthRecord:
    """Snapshot of one persisted row from `routine_source_health`."""

    routine_id: str
    source_key: str
    status: HealthStatus
    consecutive_blocks: int
    consecutive_transient: int
    backoff_until: float | None
    isolated_reason: str
    last_auth_notice_at: float | None
    last_error: str
    updated_at: float


@dataclass(frozen=True)
class StaleRoutineNotice:
    """Active routine with zero runs or unfinished setup past the dead-man window."""

    routine_id: str
    name: str
    created_at: float
    age_seconds: float
    reason: StaleReason
    explanation: str


@dataclass(frozen=True)
class WatchCursor:
    """Persisted pagination cursor for one routine watch source."""

    routine_id: str
    source_key: str
    cursor: str
    last_page_count: int
    updated_at: float


@dataclass(frozen=True)
class WatchCursorPage:
    """Cursor advance payload after scanning one or more pages of burst items."""

    cursor: str
    page_count: int
    now: float


@dataclass(frozen=True)
class SelfDeleteOutcome:
    """Result of retiring and deleting an ephemeral routine."""

    routine_id: str
    deleted: bool
    already_deleted: bool
    reason: str
    deleted_at: float


def _catalog_names() -> dict[str, str]:
    names: dict[str, str] = {connector.id: connector.name for connector in NATIVE_CONNECTORS}
    for app in APPS:
        names.setdefault(app.id, app.name)
    return names


def _is_local_source(source: str) -> bool:
    normalized = source.strip().lower()
    return normalized in _LOCAL_SOURCE_KEYS or normalized.startswith(_LOCAL_SOURCE_PREFIXES)


def _provider_from_source(source: str, catalog: dict[str, str]) -> str | None:
    normalized = source.strip().lower()
    if not normalized or _is_local_source(normalized):
        return None
    if normalized in catalog:
        return normalized
    prefix = normalized.split(".", 1)[0].split(":", 1)[0]
    mapped = _SOURCE_PREFIX_TO_PROVIDER.get(prefix, prefix)
    return mapped if mapped in catalog else None


def _contains_phrase(text: str, phrase: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", text) is not None


def _detect_requirements(
    instruction: str, declared_sources: Sequence[str], catalog: dict[str, str]
) -> tuple[list[str], bool]:
    lowered = instruction.lower()
    required: list[str] = []
    seen: set[str] = set()
    needs_local = any(_contains_phrase(lowered, phrase) for phrase in _LOCAL_PHRASES)

    for source in declared_sources:
        if _is_local_source(source):
            needs_local = True
            continue
        provider = _provider_from_source(source, catalog)
        if provider and provider not in seen:
            seen.add(provider)
            required.append(provider)

    for alias, provider in _INSTRUCTION_ALIASES:
        if provider in catalog and provider not in seen and _contains_phrase(lowered, alias):
            seen.add(provider)
            required.append(provider)

    for provider_id, display_name in catalog.items():
        token = display_name.strip().lower()
        if (
            provider_id in seen
            or len(token) < 5
            or token in _AMBIGUOUS_APP_NAMES
            or not _contains_phrase(lowered, token)
        ):
            continue
        seen.add(provider_id)
        required.append(provider_id)

    return required, needs_local


def preflight_check(
    database: sqlite3.Connection,
    instruction: str,
    declared_sources: Sequence[str] = (),
    *,
    local_mac_connected: bool = True,
) -> PreflightReport:
    """Inspect a routine instruction and declared sources against active connections."""
    catalog = _catalog_names()
    required, needs_local = _detect_requirements(instruction, declared_sources, catalog)
    saved = connections.list_connections(database)
    connected = {item.provider for item in saved if item.state == "connected"}
    reconnect_needed = {
        item.provider for item in saved if item.state == "needs_reconnect"
    } - connected

    missing: list[str] = []
    issues: list[PreflightIssue] = []
    warnings: list[str] = []

    for provider_id in required:
        if provider_id in connected:
            continue
        label = catalog.get(provider_id, provider_id)
        missing.append(provider_id)
        if provider_id in reconnect_needed:
            message = f"{label} needs reconnecting before this routine can read from it."
            issues.append(PreflightIssue("reconnect_required", provider_id, label, message))
            warnings.append(message)
        else:
            message = (
                f"{label} is not connected. Connect {label} on Connectors so this routine can run."
            )
            issues.append(PreflightIssue("missing_connector", provider_id, label, message))
            warnings.append(message)

    if needs_local and not local_mac_connected:
        message = (
            "Your Mac is offline. Runs requiring local Mac sources will pause until it reconnects."
        )
        issues.append(PreflightIssue("local_device_offline", "local_mac", "Mac", message))
        warnings.append(message)

    ready = not missing and (not needs_local or local_mac_connected)
    return PreflightReport(
        ready=ready,
        missing_connectors=tuple(missing),
        needs_local_device=needs_local,
        issues=tuple(issues),
        warnings=tuple(warnings),
    )


def backoff_seconds(consecutive_failures: int) -> float:
    """Exponential backoff capped at one hour: 60s, 120s, 240s, ..., 3600s."""
    count = max(1, consecutive_failures)
    return min(MAX_BACKOFF_SECONDS, BASE_BACKOFF_SECONDS * float(2 ** (count - 1)))


def _effective_outcome(event: SourceOutcomeEvent) -> SourceOutcome:
    if event.outcome == "transient":
        return "transient"
    if event.status_code is not None and (
        event.status_code == 429 or 500 <= event.status_code < 600
    ):
        return "transient"
    return event.outcome


def _derive_status(
    *,
    consecutive_blocks: int,
    backoff_until: float | None,
    isolated_reason: str | None,
    now: float,
) -> HealthStatus:
    if isolated_reason == "auth_failed":
        return "needs_reconnect"
    if isolated_reason == "auto_paused_blocked" or consecutive_blocks >= AUTO_PAUSE_BLOCK_THRESHOLD:
        return "paused_recommended"
    if backoff_until is not None and backoff_until > now:
        return "backoff"
    if isolated_reason is not None and isolated_reason != "blocked":
        return "isolated"
    return "healthy"


def _read_health_row(
    database: sqlite3.Connection, routine_id: str, source_key: str
) -> tuple[int, int, float | None, str | None, float | None, str | None] | None:
    row = database.execute(
        "SELECT consecutive_blocks, consecutive_transient, backoff_until, isolated_reason, "
        "last_auth_notice_at, last_error "
        "FROM routine_source_health WHERE routine_id=? AND source_key=?",
        (routine_id, source_key),
    ).fetchone()
    if row is None:
        return None
    return (
        int(row[0]),
        int(row[1]),
        float(row[2]) if row[2] is not None else None,
        str(row[3]) if row[3] is not None else None,
        float(row[4]) if row[4] is not None else None,
        str(row[5]) if row[5] is not None else None,
    )


def _upsert_health_row(
    database: sqlite3.Connection,
    routine_id: str,
    source_key: str,
    fields: tuple[int, int, float | None, str | None, float | None, str | None, float],
) -> None:
    with transaction(database):
        database.execute(
            "INSERT INTO routine_source_health "
            "(routine_id, source_key, consecutive_blocks, consecutive_transient, backoff_until, "
            "isolated_reason, last_auth_notice_at, last_error, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(routine_id, source_key) DO UPDATE SET "
            "consecutive_blocks=excluded.consecutive_blocks, "
            "consecutive_transient=excluded.consecutive_transient, "
            "backoff_until=excluded.backoff_until, "
            "isolated_reason=excluded.isolated_reason, "
            "last_auth_notice_at=excluded.last_auth_notice_at, "
            "last_error=excluded.last_error, "
            "updated_at=excluded.updated_at",
            (routine_id, source_key, *fields),
        )


def _next_health_state(
    existing: tuple[int, int, float | None, str | None, float | None, str | None] | None,
    event: SourceOutcomeEvent,
) -> tuple[
    tuple[int, int, float | None, str | None, float | None, str | None, float],
    HealthStatus,
    bool,
    str | None,
    bool,
    bool,
]:
    prev_blocks = existing[0] if existing else 0
    prev_transient = existing[1] if existing else 0
    prev_auth_notice = existing[4] if existing else None
    outcome = _effective_outcome(event)

    if outcome == "ok":
        return (
            (0, 0, None, None, None, None, event.now),
            "healthy",
            False,
            None,
            False,
            False,
        )

    if outcome == "transient":
        transient_count = prev_transient + 1
        until = event.now + backoff_seconds(transient_count)
        should_pause = prev_blocks >= AUTO_PAUSE_BLOCK_THRESHOLD
        reason = "auto_paused_blocked" if should_pause else None
        notice = AUTO_PAUSE_NOTICE if should_pause else None
        transient_status: HealthStatus = "paused_recommended" if should_pause else "backoff"
        return (
            (prev_blocks, transient_count, until, reason, prev_auth_notice, event.error, event.now),
            transient_status,
            should_pause,
            notice,
            False,
            False,
        )

    if outcome == "blocked":
        block_count = prev_blocks + 1
        until = event.now + backoff_seconds(block_count)
        should_pause = block_count >= AUTO_PAUSE_BLOCK_THRESHOLD
        reason = "auto_paused_blocked" if should_pause else "blocked"
        notice = AUTO_PAUSE_NOTICE if should_pause else None
        status: HealthStatus = "paused_recommended" if should_pause else "backoff"
        return (
            (block_count, 0, until, reason, prev_auth_notice, event.error, event.now),
            status,
            should_pause,
            notice,
            False,
            False,
        )

    should_notify = (
        prev_auth_notice is None or (event.now - prev_auth_notice) >= AUTH_NOTICE_COOLDOWN_SECONDS
    )
    next_notice_at = event.now if should_notify else prev_auth_notice
    return (
        (prev_blocks, 0, None, "auth_failed", next_notice_at, event.error, event.now),
        "needs_reconnect",
        False,
        None,
        True,
        should_notify,
    )


def record_source_outcome(
    database: sqlite3.Connection,
    routine_id: str,
    source_key: str,
    event: SourceOutcomeEvent,
) -> SourceOutcomeResult:
    """Record one source outcome and return backoff, pause, or reconnect recommendations."""
    existing = _read_health_row(database, routine_id, source_key)
    fields, status, auto_pause, pause_notice, needs_reconnect, notify = _next_health_state(
        existing, event
    )
    _upsert_health_row(database, routine_id, source_key, fields)
    return SourceOutcomeResult(
        routine_id=routine_id,
        source_key=source_key,
        status=status,
        consecutive_blocks=fields[0],
        consecutive_transient=fields[1],
        backoff_until=fields[2],
        auto_pause_recommended=auto_pause,
        pause_notice=pause_notice,
        needs_reconnect=needs_reconnect,
        should_notify_reconnect=notify,
    )


def list_source_health(
    database: sqlite3.Connection, routine_id: str, *, now: float
) -> list[SourceHealthRecord]:
    """Return persisted per-source health snapshots for `routine_id`."""
    rows = database.execute(
        "SELECT source_key, consecutive_blocks, consecutive_transient, backoff_until, "
        "isolated_reason, last_auth_notice_at, last_error, updated_at "
        "FROM routine_source_health WHERE routine_id=? ORDER BY source_key",
        (routine_id,),
    ).fetchall()
    records: list[SourceHealthRecord] = []
    for row in rows:
        blocks = int(row[1])
        transient = int(row[2])
        backoff_until = float(row[3]) if row[3] is not None else None
        isolated_reason = str(row[4]) if row[4] is not None else None
        status = _derive_status(
            consecutive_blocks=blocks,
            backoff_until=backoff_until,
            isolated_reason=isolated_reason,
            now=now,
        )
        records.append(
            SourceHealthRecord(
                routine_id=routine_id,
                source_key=str(row[0]),
                status=status,
                consecutive_blocks=blocks,
                consecutive_transient=transient,
                backoff_until=backoff_until,
                isolated_reason=isolated_reason or "",
                last_auth_notice_at=float(row[5]) if row[5] is not None else None,
                last_error=str(row[6] or ""),
                updated_at=float(row[7]),
            )
        )
    return records


def healthy_sources(
    database: sqlite3.Connection,
    routine_id: str,
    source_keys: Sequence[str],
    *,
    now: float,
) -> tuple[list[str], list[str]]:
    """Split `source_keys` into `(active_sources, isolated_sources)` at `now`."""
    health_by_key = {
        record.source_key: record for record in list_source_health(database, routine_id, now=now)
    }
    active: list[str] = []
    isolated: list[str] = []
    for key in source_keys:
        record = health_by_key.get(key)
        if record is None or record.status == "healthy":
            active.append(key)
        else:
            isolated.append(key)
    return active, isolated


def find_dead_man_stale(
    database: sqlite3.Connection,
    *,
    now: float,
    window_seconds: float = DEFAULT_DEAD_MAN_WINDOW_SECONDS,
) -> list[StaleRoutineNotice]:
    """Find active non-brief routines with zero runs or unfinished setup for >= `window_seconds`."""
    cutoff = now - window_seconds
    rows = database.execute(
        "SELECT r.id, r.name, r.created_at, r.schedule, r.next_at, r.trigger_json "
        "FROM routines r "
        "WHERE r.deleted=0 AND r.enabled=1 AND r.id NOT LIKE 'brief:%' AND r.created_at<=? "
        "AND NOT EXISTS ("
        "SELECT 1 FROM routine_runs rr WHERE rr.routine_id=r.id AND rr.task_id IS NOT NULL"
        ") "
        "ORDER BY r.created_at ASC",
        (cutoff,),
    ).fetchall()
    stale: list[StaleRoutineNotice] = []
    for row in rows:
        routine_id = str(row[0])
        name = str(row[1])
        created_at = float(row[2])
        schedule = row[3]
        next_at = row[4]
        trigger_json = str(row[5] or "")
        unfinished = schedule is None and next_at is None and trigger_json.strip() in ("", "{}")
        reason: StaleReason = "unfinished_setup" if unfinished else "zero_runs"
        explanation = (
            "This routine has been unfinished for over 24 hours. "
            "Auto-paused so it does not linger; finish setup to resume."
            if unfinished
            else "This routine has had zero runs in the last 24 hours. "
            "Auto-paused to avoid silent stalls; review its schedule or connectors to resume."
        )
        stale.append(
            StaleRoutineNotice(
                routine_id=routine_id,
                name=name,
                created_at=created_at,
                age_seconds=now - created_at,
                reason=reason,
                explanation=explanation,
            )
        )
    return stale


def get_watch_cursor(
    database: sqlite3.Connection, routine_id: str, source_key: str
) -> WatchCursor | None:
    """Read the persisted watch cursor for `(routine_id, source_key)`."""
    row = database.execute(
        "SELECT cursor, last_page_count, updated_at "
        "FROM routine_watch_cursors WHERE routine_id=? AND source_key=?",
        (routine_id, source_key),
    ).fetchone()
    if row is None:
        return None
    return WatchCursor(
        routine_id=routine_id,
        source_key=source_key,
        cursor=str(row[0]),
        last_page_count=int(row[1]),
        updated_at=float(row[2]),
    )


def advance_watch_cursor(
    database: sqlite3.Connection,
    routine_id: str,
    source_key: str,
    page: WatchCursorPage,
) -> WatchCursor:
    """Persist the latest paginated cursor so burst items are never dropped."""
    page_count = max(0, page.page_count)
    with transaction(database):
        database.execute(
            "INSERT INTO routine_watch_cursors "
            "(routine_id, source_key, cursor, last_page_count, updated_at) "
            "VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(routine_id, source_key) DO UPDATE SET "
            "cursor=excluded.cursor, "
            "last_page_count=excluded.last_page_count, "
            "updated_at=excluded.updated_at",
            (routine_id, source_key, page.cursor, page_count, page.now),
        )
    return WatchCursor(
        routine_id=routine_id,
        source_key=source_key,
        cursor=page.cursor,
        last_page_count=page_count,
        updated_at=page.now,
    )


def self_delete_routine(
    database: sqlite3.Connection,
    routine_id: str,
    *,
    reason: str,
    now: float,
) -> SelfDeleteOutcome:
    """Cleanly stop and soft-delete an ephemeral routine, clearing resilience bookkeeping."""
    found = routines.find(database, routine_id)
    cleaned_reason = reason.strip() or "Ephemeral routine completed and retired itself."
    if found is None:
        return SelfDeleteOutcome(
            routine_id=routine_id,
            deleted=False,
            already_deleted=False,
            reason=cleaned_reason,
            deleted_at=now,
        )
    if found.deleted:
        return SelfDeleteOutcome(
            routine_id=routine_id,
            deleted=False,
            already_deleted=True,
            reason=found.stop_note or cleaned_reason,
            deleted_at=now,
        )
    with transaction(database):
        routine_states.stop(database, routine_id)
        database.execute(
            "UPDATE routines SET deleted=1, enabled=0, next_at=NULL, "
            "stop_reason='watch_finished', stop_note=?, revision=revision+1 "
            "WHERE id=?",
            (cleaned_reason, routine_id),
        )
        database.execute("DELETE FROM routine_source_health WHERE routine_id=?", (routine_id,))
        database.execute("DELETE FROM routine_watch_cursors WHERE routine_id=?", (routine_id,))
    return SelfDeleteOutcome(
        routine_id=routine_id,
        deleted=True,
        already_deleted=False,
        reason=cleaned_reason,
        deleted_at=now,
    )
