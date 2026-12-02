"""Historical child replay ignores later copied stop flags while preserving the real user's Stop."""

from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from atlas import config, rerun_run
from atlas.harness.agent import Agent
from atlas.store import runs, tasks
from atlas.store.db import connect
from tests.fakes.fake_openai import FakeOpenAI
from tests.store.work_origins import NOW, asked

pytestmark = pytest.mark.anyio


async def test_a_child_can_be_replayed_after_its_original_parent_was_stopped(
    fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    with closing(connect()) as database:
        parent = asked(database, "Check Acme's renewal")
        agent = Agent(
            database,
            fake_openai.client(),
            language_model=config.language_model(),
            profile="dana",
            clock=lambda: datetime.fromtimestamp(NOW, UTC),
        )
        fake_openai.reply("The renewal is in March.")
        try:
            child = agent.run(
                "renewal-child",
                "Find the renewal date",
                trigger="job",
                toolset="child",
                parent_id=parent.id,
            )
            async for _ in child.events:
                pass
        finally:
            await agent.aclose()
        [run] = runs.recent(database)
        tasks.stop(database, parent.id, now=NOW + 60)
        database.commit()
        fake_openai.reply("The renewal is still in March.")

        result = await rerun_run.whole(
            database, run.id, fake_openai.client(), home=tmp_path / "rerun"
        )

        assert result.answer == "The renewal is still in March."
        original = tasks.find(database, parent.id)
        assert original is not None and original.stop_requested and original.status == "stopped"
