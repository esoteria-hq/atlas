"""Whether a run starts or waits (`harness.run_admission`), at the Agent's face: a run the full
queue turns away fails, and the Agent keeps none of the pictures it came with."""

import gc
import time
import weakref
from contextlib import closing

import pytest

from atlas import paths
from atlas.config import language_model
from atlas.harness import run_admission
from atlas.harness.agent import Agent
from atlas.pictures import Picture
from atlas.store.db import connect
from tests.fakes.fake_openai import FakeOpenAI

pytestmark = pytest.mark.anyio


async def test_a_run_the_full_queue_turns_away_keeps_none_of_its_pictures(
    fake_openai: FakeOpenAI,
) -> None:
    paths.config_file().write_text("execution:\n  active_tasks: 1\n  queued_tasks: 1\n")
    with closing(connect()) as connection:
        agent = Agent(
            connection, fake_openai.client(), language_model=language_model(), profile="dana"
        )
        for session in ("running", "waiting"):
            agent.admit(session, "Earlier work", trigger="job", toolset="proactive")
        connection.execute(
            "UPDATE tasks SET status='running',lease_until=? WHERE session_id='running'",
            (time.time() + 3600,),
        )
        connection.execute("UPDATE tasks SET status='ready' WHERE session_id='waiting'")
        connection.commit()

        picture = Picture(media_type="image/png", data="AAAA")
        sent = weakref.ref(picture)
        run = agent.run("full", "What is this?", trigger="chat", toolset="chat", pictures=[picture])
        ended = [event async for event in run.events]
        del picture, run
        gc.collect()
        kept = sent() is not None
        await agent.aclose()

    assert ended == [run_admission.NOT_STARTED["full"]]
    assert not kept
    assert fake_openai.requests == []


async def test_a_second_message_queued_for_a_free_place_leaves_the_first_queued_too(
    fake_openai: FakeOpenAI,
) -> None:
    """Outside Forget everything, a chat's messages queued behind work at its limit each wait
    their turn, as they always have: a later one stops none."""
    paths.config_file().write_text("execution:\n  active_tasks: 1\n  queued_tasks: 5\n")
    with closing(connect()) as connection:
        agent = Agent(
            connection, fake_openai.client(), language_model=language_model(), profile="dana"
        )
        agent.admit("running", "Earlier work", trigger="job", toolset="proactive")
        connection.execute(
            "UPDATE tasks SET status='running',lease_until=? WHERE session_id='running'",
            (time.time() + 3600,),
        )
        connection.commit()

        for text in ("When does it ship?", "And to which address?"):
            run = agent.run("chat", text, trigger="chat", toolset="chat")
            assert [event async for event in run.events] == [run_admission.NOT_STARTED["queued"]]
        statuses = [
            row[0]
            for row in connection.execute(
                "SELECT status FROM tasks WHERE session_id='chat' ORDER BY created_at"
            )
        ]
        await agent.aclose()

    assert statuses == ["ready", "ready"]
