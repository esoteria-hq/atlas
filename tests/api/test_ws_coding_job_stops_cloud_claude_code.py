"""Every way a coding job's task stops ends the user's Claude Code's job on the cloud computer: the
chat's Stop, the card's Stop, "stop" in words, the task's Stop and the engine's own (recovery). The
cloud computer is told to cancel the job directly (`/coding/cancel`), as its own task, once."""

import pytest
from fastapi.testclient import TestClient

from tests.api.coding_job_stop_cases import PATHS, stops_on_the_cloud_computer
from tests.api.coding_job_stop_cases import own_coding_agents_on as own_coding_agents_on
from tests.api.coding_job_stop_cases import upkeep_passes as upkeep_passes
from tests.api.coding_job_stop_cases import vault_key as vault_key
from tests.api.loop_passes import Passes
from tests.api.picked_repository import fake_providers as fake_providers
from tests.api.picked_repository import github as github
from tests.api.picked_repository import picked as picked
from tests.api.rpc import Rpc
from tests.api.test_ws_coding_jobs import named as named
from tests.fakes.clock import MovableClock
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("agent", ["claude_code"])
def test_every_way_a_task_stops_cancels_its_job_on_the_cloud_computer(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
    upkeep_passes: Passes,
    agent: str,
    path: str,
) -> None:
    stops_on_the_cloud_computer(
        fake_openai, rpc, browser, fake_cloud_computer, clock, upkeep_passes, agent, path
    )
