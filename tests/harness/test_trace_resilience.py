"""A failed trace write never interrupts the requested run or leaks its execution context."""

from contextlib import closing

import pytest

from atlas import config
from atlas.harness.agent import Agent
from atlas.harness.events import MessageComplete
from atlas.store import runs, tasks
from atlas.store.allowances import execution_allowance
from atlas.store.db import connect
from atlas.store.sessions import model_task_context
from tests.fakes.fake_openai import FakeOpenAI

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize("operation", ["INSERT", "UPDATE"])
async def test_a_failed_run_trace_write_leaves_the_answer_and_context_intact(
    fake_openai: FakeOpenAI, operation: str
) -> None:
    fake_openai.reply("Acme renews in March.")
    with closing(connect()) as database:
        database.execute(
            f"CREATE TRIGGER trace_unavailable BEFORE {operation} ON runs "
            "BEGIN SELECT RAISE(FAIL, 'trace store unavailable'); END"
        )
        database.commit()
        agent = Agent(
            database,
            fake_openai.client(),
            language_model=config.language_model(),
            profile="trace-resilience",
        )
        try:
            run = agent.run("renewal", "When does Acme renew?", trigger="chat", toolset="chat")
            events = [event async for event in run.events]
            assert any(
                isinstance(event, MessageComplete) and event.text == "Acme renews in March."
                for event in events
            )
            assert tasks.list_tasks(database)[0].status == "completed"
            assert runs.current.get() is None
            assert execution_allowance.get() is None
            assert model_task_context.get() is None
        finally:
            await agent.aclose()
