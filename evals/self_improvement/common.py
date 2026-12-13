"""Shared types and helpers for the empirical self-improvement benchmark suite."""

from __future__ import annotations

import base64
import os
import sqlite3
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).parent
NOW = datetime(2026, 12, 13, 15, 0, tzinfo=UTC)
UTC_ZONE = ZoneInfo("UTC")
DAY = 86_400.0


@dataclass
class CheckResult:
    scenario: str
    name: str
    kind: str
    passed: bool
    detail: str
    metric: float | None = None
    unit: str | None = None


def fresh_profile() -> tuple[Path, sqlite3.Connection]:
    root = Path(tempfile.mkdtemp(prefix="atlas-self-imp-"))
    os.environ["ATLAS_HOME"] = str(root)
    from atlas.store import db

    conn = db.connect()
    db.migrate(conn)
    return root, conn


def b64(text: str) -> str:
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


def run_check(
    scenario: str,
    name: str,
    fn: Callable[[], CheckResult],
) -> CheckResult:
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001 - benchmark records unexpected check errors as failures
        return CheckResult(scenario, name, "deterministic", False, str(exc))
