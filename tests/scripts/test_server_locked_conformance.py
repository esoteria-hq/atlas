"""Conformance checks leave Locked profiles stopped instead of expecting them to run."""

import importlib
import sys
from pathlib import Path
from types import ModuleType

import pytest

from atlas.gateway.accounts import Accounts


@pytest.fixture
def conformance(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    directory = Path(__file__).resolve().parents[2] / "infra/server/conformance"
    monkeypatch.setattr(sys, "path", [str(directory), *sys.path])
    return importlib.import_module("infra.server.conformance.run")


def test_locked_profiles_reads_only_locked_accounts(
    conformance: ModuleType, tmp_path: Path
) -> None:
    db = tmp_path / "accounts.db"
    accounts = Accounts(db)
    try:
        accounts.set_profile_token("alice", "tok-alice")
        accounts.set_profile_token("bob", "tok-bob")
        active = accounts.make_account("active@example.com", profile="alice")
        locked = accounts.make_account("locked@example.com", profile="bob")
        accounts.make_account("noprofile@example.com", profile=None)
        accounts.lock(locked.id, keep_until=1_800_000_000.0)
        assert active.profile == "alice"
    finally:
        accounts.close()

    assert conformance._locked_profiles(db) == {"bob"}


def test_locked_profiles_returns_empty_when_accounts_db_missing(
    conformance: ModuleType, tmp_path: Path
) -> None:
    assert conformance._locked_profiles(tmp_path / "missing.db") == set()


def test_locked_checks_require_serve_and_worker_inactive(
    conformance: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    states = {
        "atlas-serve@bob.service": "inactive",
        "atlas-worker@bob.service": "inactive",
    }

    def read_prop(unit: str, prop: str) -> str:
        assert prop == "ActiveState"
        return states[unit]

    monkeypatch.setitem(conformance._locked_checks.__globals__, "_unit_property", read_prop)

    checks = conformance._locked_checks(conformance.Profile("bob"))
    assert len(checks) == 2
    for _, check in checks:
        check()

    states["atlas-serve@bob.service"] = "active"
    with pytest.raises(conformance.Failed, match="expected 'inactive', got 'active'"):
        checks[0][1]()
