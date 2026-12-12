"""Locked profiles stay stopped across deploys: conformance checks their units stay inactive."""

import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from probes import expect as _expect
from probes import unit_property as _unit_property

ACCOUNTS_DB = Path("/var/lib/atlas-gateway/accounts.db")
Check = tuple[str, Callable[[], None]]


class _Units(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def units(self) -> tuple[str, str]: ...


def locked_profiles(accounts_db: Path = ACCOUNTS_DB) -> set[str]:
    """Profiles whose Account is Locked; `profilectl restart` leaves their units stopped."""
    if not accounts_db.is_file():
        return set()
    try:
        with sqlite3.connect(f"file:{accounts_db}?mode=ro", uri=True) as store:
            rows = store.execute(
                "SELECT profile FROM accounts WHERE profile IS NOT NULL AND locked_at IS NOT NULL"
            ).fetchall()
    except sqlite3.OperationalError:
        return set()
    return {row[0] for row in rows}


def checks(profile: _Units) -> list[Check]:
    return [
        (
            f"locked {profile.name}'s {unit} stays stopped",
            lambda unit=unit: _expect(_unit_property(unit, "ActiveState"), "inactive"),
        )
        for unit in profile.units
    ]
