"""Atlas Code workspace bindings per session: repo/worktree root, target device, approval mode,
optional advisor (reviewer) model, mid-turn model override, and step budget."""

import sqlite3
from dataclasses import dataclass
from typing import Literal, cast

from atlas.store.db import transaction

type CodeApprovalMode = Literal["plan", "ask", "auto"]

DEFAULT_CODE_STEP_BUDGET = 90
_VALID_MODES: frozenset[str] = frozenset({"plan", "ask", "auto"})


@dataclass(frozen=True)
class CodeSession:
    """Persistent Atlas Code workspace configuration for one session."""

    session_id: str
    workspace_root: str
    device_id: str | None = None
    branch: str | None = None
    repo: str | None = None
    approval_mode: CodeApprovalMode = "ask"
    advisor_model: str | None = None
    model_override: str | None = None
    step_budget: int = DEFAULT_CODE_STEP_BUDGET
    updated_at: float = 0.0


def _row_to_session(row: sqlite3.Row) -> CodeSession:
    raw_mode = str(row["approval_mode"])
    mode: CodeApprovalMode = cast(CodeApprovalMode, raw_mode if raw_mode in _VALID_MODES else "ask")
    return CodeSession(
        session_id=str(row["session_id"]),
        workspace_root=str(row["workspace_root"]),
        device_id=str(row["device_id"]) if row["device_id"] is not None else None,
        branch=str(row["branch"]) if row["branch"] is not None else None,
        repo=str(row["repo"]) if row["repo"] is not None else None,
        approval_mode=mode,
        advisor_model=str(row["advisor_model"]) if row["advisor_model"] is not None else None,
        model_override=str(row["model_override"]) if row["model_override"] is not None else None,
        step_budget=int(row["step_budget"]),
        updated_at=float(row["updated_at"]),
    )


def get(connection: sqlite3.Connection, session_id: str) -> CodeSession | None:
    """Return the Atlas Code workspace binding for `session_id`, or None."""
    row = connection.execute(
        """
        SELECT session_id, workspace_root, device_id, branch, repo, approval_mode,
               advisor_model, model_override, step_budget, updated_at
        FROM code_sessions
        WHERE session_id = ?
        """,
        (session_id,),
    ).fetchone()
    return _row_to_session(row) if row is not None else None


def upsert(
    connection: sqlite3.Connection,
    *,
    session_id: str,
    workspace_root: str,
    now: float,
    device_id: str | None = None,
    branch: str | None = None,
    repo: str | None = None,
    approval_mode: CodeApprovalMode = "ask",
    advisor_model: str | None = None,
    model_override: str | None = None,
    step_budget: int = DEFAULT_CODE_STEP_BUDGET,
) -> CodeSession:
    """Create or replace the Atlas Code workspace binding for `session_id`."""
    if approval_mode not in _VALID_MODES:
        raise ValueError(f"Unsupported approval_mode: {approval_mode!r}")
    if step_budget < 1:
        raise ValueError(f"step_budget must be >= 1, got {step_budget}")
    with transaction(connection):
        connection.execute(
            """
            INSERT INTO code_sessions (
                session_id, workspace_root, device_id, branch, repo,
                approval_mode, advisor_model, model_override, step_budget, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(session_id) DO UPDATE SET
                workspace_root = excluded.workspace_root,
                device_id = excluded.device_id,
                branch = excluded.branch,
                repo = excluded.repo,
                approval_mode = excluded.approval_mode,
                advisor_model = excluded.advisor_model,
                model_override = excluded.model_override,
                step_budget = excluded.step_budget,
                updated_at = excluded.updated_at
            """,
            (
                session_id,
                workspace_root,
                device_id,
                branch,
                repo,
                approval_mode,
                advisor_model,
                model_override,
                step_budget,
                now,
            ),
        )
    return CodeSession(
        session_id=session_id,
        workspace_root=workspace_root,
        device_id=device_id,
        branch=branch,
        repo=repo,
        approval_mode=approval_mode,
        advisor_model=advisor_model,
        model_override=model_override,
        step_budget=step_budget,
        updated_at=now,
    )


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
