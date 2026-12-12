"""The builder, as root, reads what keeps each profile's model from being called from the profile's
own database (`ServerHands.model_problem`): the cause in the server's words and how many runs wait,
never the words the user reads, and it changes nothing there."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from atlas import paths
from atlas.builder.builder import ModelProblem
from atlas.store import model_holds, tasks
from atlas.store.db import connect
from infra.server import profiles
from tests.store.test_queued_event_work import admitted_event

CAUSE = "DeepSeek's account (key DEEPSEEK_API_KEY) is out of credit"
WORDS = "Atlas's AI service is out of credit. That's on our side, not something you did."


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


def hold(home: Path, runs: int, cause: str | None) -> None:
    with closing(connect()) as database:
        for number in range(runs):
            admitted_event(database, number)
            database.execute("UPDATE tasks SET status='waiting' WHERE id=?", (f"event-{number}",))
            task = tasks.find(database, f"event-{number}")
            assert task is not None
            model_holds.hold(database, task, WORDS, cause=cause or "", now=1.0, raises=False)
        if cause is None:
            database.execute("UPDATE model_problem SET cause=NULL")
            database.commit()


def test_a_profile_holding_work_says_why_in_the_servers_words_and_how_many_runs_wait(
    sam: Path,
) -> None:
    hold(sam, 2, CAUSE)

    assert profiles.ServerHands().model_problem("sam") == ModelProblem(CAUSE, held=2)


def test_a_profile_whose_model_works_or_has_no_database_has_no_problem(sam: Path) -> None:
    assert profiles.ServerHands().model_problem("sam") is None
    assert profiles.ServerHands().model_problem("kim") is None


def test_a_problem_an_older_release_kept_still_counts_without_its_cause(sam: Path) -> None:
    hold(sam, 1, None)

    found = profiles.ServerHands().model_problem("sam")

    assert found is not None and found.held == 1
    assert WORDS not in found.cause and "log" in found.cause


def test_reading_it_never_writes_the_profiles_database(sam: Path) -> None:
    hold(sam, 1, CAUSE)
    database = paths.database(sam)
    with closing(sqlite3.connect(database)) as writing:
        writing.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    before = database.read_bytes()

    profiles.ServerHands().model_problem("sam")

    assert database.read_bytes() == before
