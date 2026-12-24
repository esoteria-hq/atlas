"""Own-profile `atlas trace` reads open SQLite read-only without migrating or blocking the live
engine, while writable actions keep read-write access."""

import os
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from atlas import config, paths, trace_profiles
from atlas.store import db, runs, trace_outbox
from atlas.store.sessions import create_session
from tests.fakes.fake_openai import FakeOpenAI
from tests.trace_command_cases import at_hour, atlas, ran_at, refused, refused_copy


def test_own_profile_read_only_never_migrates_writes_or_touches_mtime(
    isolated_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with closing(db.connect()) as database:
        run_id = ran_at(database, "own-session", at_hour(14))

    db_path = paths.database()
    earlier = db_path.stat().st_mtime - 60
    os.utime(db_path, (earlier, earlier))
    before_mtime_ns = db_path.stat().st_mtime_ns

    def forbid_migrate(*_args: object, **_kwargs: object) -> list[str]:
        raise AssertionError("db.migrate must not run on a read-only trace connection")

    monkeypatch.setattr(db, "migrate", forbid_migrate)

    with trace_profiles.opened(
        rep=None,  # allow-word: rep
        every=False,
        root=tmp_path,
    ) as profiles:
        [profile] = profiles
        assert not profile.other
        assert [run.id for run in runs.recent(profile.database)] == [run_id]
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            profile.database.execute("DELETE FROM runs")

    listed = atlas(isolated_home, "trace", "list")

    assert run_id in listed
    assert db_path.stat().st_mtime_ns == before_mtime_ns


def test_own_profile_read_only_succeeds_while_live_engine_holds_write_lock(
    isolated_home: Path, tmp_path: Path
) -> None:
    with closing(db.connect()) as database:
        run_id = ran_at(database, "locked-session", at_hour(14))
        database.execute(
            "DELETE FROM applied_migrations"
            " WHERE rowid = (SELECT max(rowid) FROM applied_migrations)"
        )

    live = db.open_database()
    try:
        live.execute("BEGIN IMMEDIATE")
        create_session(live, "in-flight", source="chat", model="gpt-6-luna", now=1.0)
        with trace_profiles.opened(
            rep=None,  # allow-word: rep
            every=False,
            root=tmp_path,
        ) as [profile]:
            assert [run.id for run in runs.recent(profile.database)] == [run_id]

        listed = atlas(isolated_home, "trace", "list")
        assert run_id in listed
    finally:
        live.execute("ROLLBACK")
        live.close()


@pytest.mark.no_database
def test_own_profile_without_database_raises_no_profile_without_creating_files(
    isolated_home: Path, tmp_path: Path
) -> None:
    db_path = paths.database()
    assert not db_path.exists()

    with (
        pytest.raises(trace_profiles.NoProfile),
        trace_profiles.opened(
            rep=None,  # allow-word: rep
            every=False,
            root=tmp_path,
        ),
    ):
        pass

    status, stderr = refused(isolated_home, "trace", "list")
    assert status == 1
    assert stderr.startswith("atlas trace: no profile ")
    assert not db_path.exists()


def test_one_honours_writable_for_own_profile(
    isolated_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with closing(db.connect()) as database:
        run_id = ran_at(database, "one-session", at_hour(14))

    own_name = config.profile_name()

    def forbid_migrate(*_args: object, **_kwargs: object) -> list[str]:
        raise AssertionError("db.migrate must not run for read-only trace_profiles.one")

    with monkeypatch.context() as scoped:
        scoped.setattr(db, "migrate", forbid_migrate)
        with trace_profiles.one(own_name, root=tmp_path, writable=False) as ro:
            assert [run.id for run in runs.recent(ro)] == [run_id]
            with pytest.raises(sqlite3.OperationalError, match="readonly"):
                ro.execute("DELETE FROM runs")

    with trace_profiles.one(own_name, root=tmp_path, writable=True) as rw:
        second_id = ran_at(rw, "one-session-2", at_hour(15))
    with closing(db.connect()) as check:
        assert {run.id for run in runs.recent(check)} == {run_id, second_id}


def test_writable_own_profile_and_outbox_mutations_still_work(
    fake_openai: FakeOpenAI, isolated_home: Path, tmp_path: Path
) -> None:
    with trace_profiles.opened(
        rep=None,  # allow-word: rep
        every=False,
        root=tmp_path,
        writable=True,
    ) as [profile]:
        seeded = ran_at(profile.database, "writable-session", at_hour(14))

    with closing(db.connect()) as check:
        assert seeded in {run.id for run in runs.recent(check)}

    refused_copy(fake_openai)
    assert atlas(isolated_home, "trace", "outbox", "retry") == (
        "1 refused item(s) go again at the next copy.\n"
    )

    refused_copy(fake_openai)
    with closing(db.connect()) as check:
        [refused_item] = trace_outbox.refused(check)
    assert atlas(isolated_home, "trace", "outbox", "discard", "--id", str(refused_item.id)) == (
        "1 refused item(s) discarded.\n"
    )
