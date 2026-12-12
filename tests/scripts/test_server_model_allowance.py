"""The builder, as root, reads what an invited guest's model calls cost from their profile's own
database without writing it (`ServerHands.model_spend`), reads whether their config.yaml says the
Model allowance is used up, and has the profile's own user write it (`atlas model-allowance`)."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from atlas import config, paths
from atlas.store.db import connect
from atlas.store.usage import Usage, record_usage
from infra.server import profiles

STARTED = 1_800_000_000.0


@pytest.fixture
def sam(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Profile sam's home on the server, its database made by its own engine."""
    monkeypatch.setattr(paths, "PROFILE_HOMES", tmp_path / "profiles")
    home = profiles.Profile("sam").atlas_home
    home.mkdir(parents=True)
    monkeypatch.setenv("ATLAS_HOME", str(home))
    with closing(connect()):
        pass
    return home


def spent(at: float, usd: float) -> None:
    with closing(connect()) as database:
        record_usage(
            database,
            None,
            task="run",
            model="deepseek-flash",
            usage=Usage(cost_usd=usd),
            call_id=f"call-{at}",
            now=at,
        )


def test_the_spend_counted_is_every_model_call_since_the_week_started(sam: Path) -> None:
    spent(STARTED - 60, 4.0)
    spent(STARTED + 60, 2.5)
    spent(STARTED + 3600, 0.25)

    assert profiles.ServerHands().model_spend("sam", STARTED) == pytest.approx(2.75)


def test_a_profile_with_no_database_has_spent_nothing(sam: Path) -> None:
    assert profiles.ServerHands().model_spend("kim", STARTED) == 0.0


def test_reading_the_spend_never_writes_the_profiles_database(sam: Path) -> None:
    spent(STARTED + 60, 2.5)
    database = paths.database(sam)
    with closing(sqlite3.connect(database)) as writing:
        writing.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    before = database.read_bytes()

    profiles.ServerHands().model_spend("sam", STARTED)

    assert database.read_bytes() == before


def test_whether_its_used_up_is_read_from_the_profiles_config(sam: Path) -> None:
    before = profiles.ServerHands().allowance_used_up("sam")
    config.save_model_allowance(used_up=True)

    assert (before, profiles.ServerHands().allowance_used_up("sam")) == (False, True)


def test_the_profiles_own_user_writes_it(sam: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[tuple[str, ...]] = []

    def as_profile(_profile: profiles.Profile, *args: str) -> None:
        asked.append(args)

    monkeypatch.setattr(profiles, "as_profile", as_profile)

    profiles.ServerHands().set_allowance_used_up("sam", used_up=True)
    profiles.ServerHands().set_allowance_used_up("sam", used_up=False)

    assert asked == [("model-allowance", "used-up"), ("model-allowance", "lifted")]
