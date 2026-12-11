"""Root's profilectl leaves the Accounts store writable by the gateway, which signs users in."""

import os
import sqlite3
from pathlib import Path

import pytest

from atlas import paths
from infra.server import profiles


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "atlas-gateway").mkdir()
    path = tmp_path / "atlas-gateway" / "accounts.db"
    monkeypatch.setattr(paths, "GATEWAY_ACCOUNTS", path)
    return path


def modes(store: Path) -> dict[str, int]:
    return {path.name: path.stat().st_mode & 0o777 for path in store.parent.iterdir()}


def test_a_new_store_is_group_writable(store: Path) -> None:
    with profiles.open_accounts() as accounts:
        accounts.every_account()

    assert modes(store) == {"accounts.db": 0o660}


def test_a_store_left_read_only_for_the_gateway_is_repaired(store: Path) -> None:
    sqlite3.connect(store).execute("PRAGMA journal_mode=WAL").close()
    store.chmod(0o640)
    for suffix in ("-wal", "-shm"):
        store.with_name(store.name + suffix).touch(0o640)

    with profiles.open_accounts():
        assert set(modes(store).values()) == {0o660}


def test_the_umask_comes_back_even_when_the_store_cant_be_made(
    store: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(paths, "GATEWAY_ACCOUNTS", store.parent / "missing" / "accounts.db")
    before = os.umask(0o022)
    os.umask(before)

    with pytest.raises(OSError), profiles.open_accounts():
        pass

    now = os.umask(before)
    assert now == before
