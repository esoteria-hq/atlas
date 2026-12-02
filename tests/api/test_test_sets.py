"""Test sets: real runs an Admin saves by name in Langfuse, then Reruns before a release, each from
its own profile, the results recorded there as an experiment and said run by run."""

import asyncio
import sqlite3
from collections.abc import Generator
from contextlib import closing, contextmanager
from pathlib import Path

from atlas import trace_sets as test_sets
from atlas.integrations.langfuse import Langfuse
from atlas.langfuse_config import LangfuseSettings
from atlas.store import run_marks, runs
from atlas.store.db import connect
from tests.fakes.fake_langfuse import ADDRESS, PUBLIC_KEY, SECRET_KEY, FakeLangfuse
from tests.fakes.fake_openai import FakeOpenAI
from tests.trace_command_cases import chat

SETTINGS = LangfuseSettings(ADDRESS, PUBLIC_KEY, SECRET_KEY)


@contextmanager
def _profile(name: str) -> Generator[sqlite3.Connection]:
    assert name == "dana"
    with closing(connect()) as database:
        yield database


async def saved_then_rerun(
    fake_langfuse: FakeLangfuse,
    fake_openai: FakeOpenAI,
    run_ids: list[str],
    test_set: str = "renewals",
) -> list[test_sets.Result]:
    async with fake_langfuse.client() as http:
        langfuse = Langfuse(SETTINGS, http)
        with closing(connect()) as database:
            for run_id in run_ids:
                await test_sets.save(langfuse, database, run_id, test_set=test_set, profile="dana")
        return await test_sets.rerun(
            langfuse, test_set, fake_openai.client(), open_profile=_profile, name="release-42"
        )


def test_a_saved_set_reruns_each_run_and_records_the_experiment(
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply("March.")
    fake_openai.reply("April.")
    chat(fake_openai, "When does Acme renew?")
    chat(fake_openai, "When does Globex renew?")
    with closing(connect()) as database:
        second, first = runs.recent(database)
    fake_langfuse = FakeLangfuse()
    fake_openai.reply("March, per the contract.")
    fake_openai.reply("April.")

    results = asyncio.run(saved_then_rerun(fake_langfuse, fake_openai, [first.id, second.id]))

    assert [(result.run_id, result.recorded, result.answer) for result in results] == [
        (first.id, "March.", "March, per the contract."),
        (second.id, "April.", "April."),
    ]
    items = fake_langfuse.datasets["renewals"]
    assert {item["sourceTraceId"] for item in items.values()} == {first.id, second.id}
    assert all(item["expectedOutput"] in ("March.", "April.") for item in items.values())
    experiment = fake_langfuse.experiment_items()
    assert {said["langfuse.experiment.item.id"] for said in experiment} == set(items)
    assert {said["langfuse.experiment.name"] for said in experiment} == {"release-42"}
    assert {said["langfuse.experiment.dataset.id"] for said in experiment} == {"dataset-renewals"}
    assert {said["langfuse.environment"] for said in experiment} == {"rerun"}
    # Saved, each run is marked, so the start a Rerun reads stays as long as its work.
    with closing(connect()) as database:
        assert all(
            run_marks.marks_of(database, run.id).get(run_marks.TEST_SET) == 1
            for run in (first, second)
        )


def test_a_test_set_named_with_any_characters_saves_and_reruns(fake_openai: FakeOpenAI) -> None:
    fake_openai.reply("March.")
    chat(fake_openai, "When does Acme renew?")
    with closing(connect()) as database:
        [run] = runs.recent(database)
    fake_langfuse = FakeLangfuse()
    fake_openai.reply("March.")

    [result] = asyncio.run(
        saved_then_rerun(fake_langfuse, fake_openai, [run.id], test_set="q4/renewals #1")
    )

    assert result.run_id == run.id
    assert set(fake_langfuse.datasets) == {"q4/renewals #1"}
    [said] = fake_langfuse.experiment_items()
    assert said["langfuse.experiment.dataset.id"] == "dataset-q4/renewals #1"


def test_saving_a_run_again_keeps_one_item(fake_openai: FakeOpenAI) -> None:
    fake_openai.reply("March.")
    chat(fake_openai, "When does Acme renew?")
    with closing(connect()) as database:
        [run] = runs.recent(database)
    fake_langfuse = FakeLangfuse()

    async def twice() -> None:
        async with fake_langfuse.client() as http:
            langfuse = Langfuse(SETTINGS, http)
            with closing(connect()) as database:
                for _ in range(2):
                    await test_sets.save(
                        langfuse, database, run.id, test_set="renewals", profile="dana"
                    )

    asyncio.run(twice())

    assert len(fake_langfuse.datasets["renewals"]) == 1


def test_a_server_rerun_records_experiment_lifecycle_in_the_source_reps_profile(
    fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    from atlas import paths, trace_profiles

    fake_openai.reply("March.")
    chat(fake_openai, "When does Acme renew?")
    fake_langfuse = FakeLangfuse()
    root = tmp_path / "profiles"
    rep_database = root / "dana" / ".atlas" / "atlas.db"
    rep_database.parent.mkdir(parents=True)
    with closing(connect()) as database, closing(sqlite3.connect(rep_database)) as copy:
        [run] = runs.recent(database)
        database.backup(copy)
    paths.config_file().write_text("profile: admin\n")
    fake_openai.reply("March again.")

    async def rerun() -> None:
        async with fake_langfuse.client() as http:
            langfuse = Langfuse(SETTINGS, http)
            with trace_profiles.one("dana", root=root, writable=True) as database:
                await test_sets.save(
                    langfuse, database, run.id, test_set="renewals", profile="dana"
                )
            await test_sets.rerun(
                langfuse,
                "renewals",
                fake_openai.client(),
                name="release-server",
                open_profile=lambda name: trace_profiles.one(name, root=root, writable=True),
            )

    asyncio.run(rerun())

    with closing(connect()) as own, closing(sqlite3.connect(rep_database)) as rep:
        assert own.execute("SELECT count(*) FROM trace_experiments").fetchone() == (0,)
        assert rep.execute("SELECT source_run_id FROM trace_experiments").fetchall() == [(run.id,)]
