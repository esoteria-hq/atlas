"""Atlas Code workspace bindings per session: repo/worktree root, target device, approval mode,
optional advisor (reviewer) model, mid-turn model and effort overrides, and step budget."""

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, cast

from atlas.coding_agent_kinds import ATLAS, PI, USERS, is_acp_agent
from atlas.store.db import transaction

type CodeApprovalMode = Literal["plan", "ask", "auto"]
type CodeEffort = Literal["low", "medium", "high"]
type CodeAdvisorEffort = Literal["low", "medium", "high", "xhigh", "max"]
type CodeGrantScope = Literal["tool", "shell_cmd", "deny_unsandboxed"]

AUTO_ADVISOR_MODEL = "auto"
DEFAULT_ADVISOR_EFFORT: CodeAdvisorEffort = "max"
DEFAULT_CODE_STEP_BUDGET = 90
DEFAULT_CODE_HARNESS = ATLAS
_BUILT_IN_HARNESSES: frozenset[str] = frozenset({ATLAS, PI, *USERS})
_VALID_MODES: frozenset[str] = frozenset({"plan", "ask", "auto"})
_VALID_EFFORTS: frozenset[str] = frozenset({"low", "medium", "high"})
_VALID_ADVISOR_EFFORTS: frozenset[str] = frozenset({"low", "medium", "high", "xhigh", "max"})
_VALID_GRANT_SCOPES: frozenset[str] = frozenset({"tool", "shell_cmd", "deny_unsandboxed"})


def is_valid_harness(harness: str) -> bool:
    """Whether `harness` names Atlas Code, a built-in external CLI, or an `acp:<slug>` harness."""
    return harness in _BUILT_IN_HARNESSES or is_acp_agent(harness)


@dataclass(frozen=True)
class CodeSession:
    """Persistent Atlas Code workspace configuration for one session."""

    session_id: str
    workspace_root: str
    device_id: str | None = None
    branch: str = ""
    repo: str = ""
    approval_mode: CodeApprovalMode = "ask"
    advisor_model: str | None = None
    model_override: str | None = None
    step_budget: int = DEFAULT_CODE_STEP_BUDGET
    updated_at: float = 0.0
    effort_override: CodeEffort | None = None
    harness: str = DEFAULT_CODE_HARNESS
    external_session_id: str | None = None
    advisor_effort: CodeAdvisorEffort | None = None


def _row_to_session(row: tuple[object, ...]) -> CodeSession:
    (
        session_id,
        workspace_root,
        device_id,
        branch,
        repo,
        raw_mode_val,
        advisor_model,
        model_override,
        step_budget,
        updated_at,
        raw_effort,
        raw_harness,
        external_session_id,
        raw_advisor_effort,
    ) = row
    raw_mode = str(raw_mode_val)
    mode: CodeApprovalMode = cast(CodeApprovalMode, raw_mode if raw_mode in _VALID_MODES else "ask")
    effort = cast(CodeEffort, raw_effort) if raw_effort in _VALID_EFFORTS else None
    advisor_effort = (
        cast(CodeAdvisorEffort, raw_advisor_effort)
        if raw_advisor_effort in _VALID_ADVISOR_EFFORTS
        else None
    )
    harness_val = str(raw_harness) if raw_harness is not None else DEFAULT_CODE_HARNESS
    harness = harness_val if is_valid_harness(harness_val) else DEFAULT_CODE_HARNESS
    return CodeSession(
        session_id=str(session_id),
        workspace_root=str(workspace_root),
        device_id=str(device_id) if device_id is not None else None,
        branch=str(branch) if branch is not None else "",
        repo=str(repo) if repo is not None else "",
        approval_mode=mode,
        advisor_model=str(advisor_model) if advisor_model is not None else None,
        model_override=str(model_override) if model_override is not None else None,
        step_budget=int(cast(int, step_budget)),
        updated_at=float(cast(float, updated_at)),
        effort_override=effort,
        harness=harness,
        external_session_id=str(external_session_id) if external_session_id is not None else None,
        advisor_effort=advisor_effort,
    )


_COLUMNS = """
    session_id, workspace_root, device_id, branch, repo, approval_mode,
    advisor_model, model_override, step_budget, updated_at, effort_override,
    harness, external_session_id, advisor_effort
"""


def get(connection: sqlite3.Connection, session_id: str) -> CodeSession | None:
    """Return the Atlas Code workspace binding for `session_id`, or None."""
    row = connection.execute(
        f"SELECT {_COLUMNS} FROM code_sessions WHERE session_id = ?",
        (session_id,),
    ).fetchone()
    return _row_to_session(row) if row is not None else None


def list_sessions(connection: sqlite3.Connection, limit: int = 50) -> list[CodeSession]:
    """Atlas Code workspace bindings, most recently updated first."""
    rows = connection.execute(
        f"SELECT {_COLUMNS} FROM code_sessions ORDER BY updated_at DESC, session_id LIMIT ?",
        (max(0, limit),),
    ).fetchall()
    return [_row_to_session(row) for row in rows]


def list_by_ids(
    connection: sqlite3.Connection, session_ids: Sequence[str]
) -> dict[str, CodeSession]:
    """The Atlas Code workspace bindings among `session_ids`, by session id (absent: a chat)."""
    unique = list(dict.fromkeys(session_ids))
    found: dict[str, CodeSession] = {}
    # SQLite caps bound parameters per statement, so look the ids up in bounded chunks.
    for start in range(0, len(unique), 500):
        chunk = unique[start : start + 500]
        marks = ", ".join("?" for _ in chunk)
        rows = connection.execute(
            f"SELECT {_COLUMNS} FROM code_sessions WHERE session_id IN ({marks})",
            chunk,
        ).fetchall()
        for row in rows:
            session = _row_to_session(row)
            found[session.session_id] = session
    return found


def upsert(connection: sqlite3.Connection, session: CodeSession) -> CodeSession:
    """Create or replace the Atlas Code workspace binding for `session.session_id`."""
    if session.approval_mode not in _VALID_MODES:
        raise ValueError(f"Unsupported approval_mode: {session.approval_mode!r}")
    if session.step_budget < 1:
        raise ValueError(f"step_budget must be >= 1, got {session.step_budget}")
    if session.effort_override is not None and session.effort_override not in _VALID_EFFORTS:
        raise ValueError(f"Unsupported effort_override: {session.effort_override!r}")
    if session.advisor_effort is not None and session.advisor_effort not in _VALID_ADVISOR_EFFORTS:
        raise ValueError(f"Unsupported advisor_effort: {session.advisor_effort!r}")
    if not is_valid_harness(session.harness):
        raise ValueError(f"Unsupported harness: {session.harness!r}")
    with transaction(connection):
        connection.execute(
            """
            INSERT INTO code_sessions (
                session_id, workspace_root, device_id, branch, repo,
                approval_mode, advisor_model, model_override, step_budget, updated_at,
                effort_override, harness, external_session_id, advisor_effort
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(session_id) DO UPDATE SET
                workspace_root = excluded.workspace_root,
                device_id = excluded.device_id,
                branch = excluded.branch,
                repo = excluded.repo,
                approval_mode = excluded.approval_mode,
                advisor_model = excluded.advisor_model,
                model_override = excluded.model_override,
                step_budget = excluded.step_budget,
                updated_at = excluded.updated_at,
                effort_override = excluded.effort_override,
                harness = excluded.harness,
                external_session_id = excluded.external_session_id,
                advisor_effort = excluded.advisor_effort
            """,
            (
                session.session_id,
                session.workspace_root,
                session.device_id,
                session.branch or None,
                session.repo or None,
                session.approval_mode,
                session.advisor_model,
                session.model_override,
                session.step_budget,
                session.updated_at,
                session.effort_override,
                session.harness,
                session.external_session_id,
                session.advisor_effort,
            ),
        )
    return session


def set_external_session_id(
    connection: sqlite3.Connection,
    session_id: str,
    external_session_id: str | None,
    *,
    now: float,
) -> bool:
    """Persist or clear the external CLI resume handle for `session_id`."""
    cleaned = external_session_id.strip() if isinstance(external_session_id, str) else None
    with transaction(connection):
        cur = connection.execute(
            "UPDATE code_sessions SET external_session_id = ?, updated_at = ? WHERE session_id = ?",
            (cleaned or None, now, session_id),
        )
    return cur.rowcount > 0


def set_model_override(
    connection: sqlite3.Connection, session_id: str, model: str | None, *, now: float
) -> bool:
    """Update the session's mid-turn model override; returns True when the session existed."""
    with transaction(connection):
        cur = connection.execute(
            "UPDATE code_sessions SET model_override = ?, updated_at = ? WHERE session_id = ?",
            (model, now, session_id),
        )
    return cur.rowcount > 0


def set_advisor_model(
    connection: sqlite3.Connection, session_id: str, advisor_model: str | None, *, now: float
) -> bool:
    """Update the session's reviewer (advisor) model; returns True when the session existed."""
    with transaction(connection):
        cur = connection.execute(
            "UPDATE code_sessions SET advisor_model = ?, updated_at = ? WHERE session_id = ?",
            (advisor_model, now, session_id),
        )
    return cur.rowcount > 0


def set_advisor_effort(
    connection: sqlite3.Connection,
    session_id: str,
    advisor_effort: CodeAdvisorEffort | None,
    *,
    now: float,
) -> bool:
    """Update the session's reviewer (advisor) reasoning effort; returns True when found."""
    if advisor_effort is not None and advisor_effort not in _VALID_ADVISOR_EFFORTS:
        raise ValueError(f"Unsupported advisor_effort: {advisor_effort!r}")
    with transaction(connection):
        cur = connection.execute(
            "UPDATE code_sessions SET advisor_effort = ?, updated_at = ? WHERE session_id = ?",
            (advisor_effort, now, session_id),
        )
    return cur.rowcount > 0


def set_approval_mode(
    connection: sqlite3.Connection,
    session_id: str,
    approval_mode: CodeApprovalMode,
    *,
    now: float,
) -> bool:
    """Update the session's approval mode (`plan`, `ask`, or `auto`)."""
    if approval_mode not in _VALID_MODES:
        raise ValueError(f"Unsupported approval_mode: {approval_mode!r}")
    with transaction(connection):
        cur = connection.execute(
            "UPDATE code_sessions SET approval_mode = ?, updated_at = ? WHERE session_id = ?",
            (approval_mode, now, session_id),
        )
    return cur.rowcount > 0


def delete(connection: sqlite3.Connection, session_id: str) -> bool:
    """Delete the Atlas Code workspace binding for `session_id`."""
    with transaction(connection):
        cur = connection.execute("DELETE FROM code_sessions WHERE session_id = ?", (session_id,))
    return cur.rowcount > 0


def grant_session_allow(
    connection: sqlite3.Connection,
    session_id: str,
    scope: CodeGrantScope,
    pattern: str,
    *,
    now: float,
) -> None:
    """Record a session-scoped allow rule or per-turn denial marker for `session_id`."""
    if scope not in _VALID_GRANT_SCOPES:
        raise ValueError(f"Unsupported grant scope: {scope!r}")
    cleaned = pattern.strip()
    if not cleaned:
        raise ValueError("Grant pattern must be non-empty.")
    with transaction(connection):
        connection.execute(
            """
            INSERT INTO code_session_grants (session_id, scope, pattern, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(session_id, scope, pattern) DO UPDATE SET created_at = excluded.created_at
            """,
            (session_id, scope, cleaned, now),
        )


def has_session_allow(
    connection: sqlite3.Connection,
    session_id: str,
    scope: CodeGrantScope,
    pattern: str,
) -> bool:
    """Whether `session_id` holds a grant or marker matching `(scope, pattern)` (or `*`)."""
    cleaned = pattern.strip()
    if not cleaned:
        return False
    row = connection.execute(
        """
        SELECT 1 FROM code_session_grants
        WHERE session_id = ? AND scope = ? AND (pattern = ? OR pattern = '*')
        LIMIT 1
        """,
        (session_id, scope, cleaned),
    ).fetchone()
    return row is not None
