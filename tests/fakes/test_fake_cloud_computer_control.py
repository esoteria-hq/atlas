"""The pretend cloud computer keeps one holder per task, as the service does (one `Control` per task
id, `cloud_computer/cloud_computer/browsers.py` `control`): the user's Take over of one task's
browser holds that task alone, a demonstration starting holds its own task, and each answer is
held to the service's wire at teardown (`tests/conftest.py`)."""

from collections.abc import AsyncIterator

import httpx
import pytest

from atlas.integrations.cloud_computer_screen import screen_holder
from atlas.integrations.cloud_computer_types import Holder
from tests.fakes.fake_cloud_computer import ADDRESS, KEY, FakeCloudComputer

pytestmark = pytest.mark.anyio


@pytest.fixture
def fake() -> FakeCloudComputer:
    return FakeCloudComputer()


@pytest.fixture
async def http(fake: FakeCloudComputer) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(
        transport=fake, base_url=ADDRESS, headers={"Authorization": f"Bearer {KEY}"}
    ) as client:
        yield client


async def test_a_take_over_of_one_task_holds_that_task_alone(
    fake: FakeCloudComputer, http: httpx.AsyncClient
) -> None:
    computer = fake.client()
    try:
        await computer.take_over("chat-a", "task-a")

        taken = await screen_holder(http, "task-a")
        other = await screen_holder(http, "task-b")
        await computer.hand_back("chat-a", "task-a")
        back = await screen_holder(http, "task-a")
    finally:
        await computer.aclose()

    assert taken is not None and taken.held_by == "user"
    assert other == Holder("atlas", 0)
    assert back is not None and back.held_by == "atlas" and back.epoch > taken.epoch


async def test_a_demonstration_starting_holds_its_own_task_alone(
    fake: FakeCloudComputer, http: httpx.AsyncClient
) -> None:
    started = await http.post(
        "/screen/teaching/start", json={"id": "demo", "task_id": "task-a", "epoch": 0}
    )

    assert started.json()["control"]["holder"] == "rep"  # allow-word: rep - the service's word
    held = await screen_holder(http, "task-a")
    assert held is not None and held.held_by == "user"
    assert await screen_holder(http, "task-b") == Holder("atlas", 0)
