"""Every way a coding job's task stops ends a Claude Code job on the user's Mac, through its
own driver: the Mac is asked `coding.stop` once, and no later pass asks again."""

import pytest
from fastapi.testclient import TestClient

from tests.api.coding_job_stop_cases import PATHS, stop_on_the_mac
from tests.api.coding_job_stop_cases import own_coding_agents_on as own_coding_agents_on
from tests.api.coding_job_stop_cases import vault_key as vault_key
from tests.api.fake_mac import mac_on_the_line
from tests.api.picked_repository import fake_providers as fake_providers
from tests.api.picked_repository import github as github
from tests.api.picked_repository import picked as picked
from tests.api.rpc import Rpc
from tests.api.test_ws_coding_job_on_the_mac import ON_THE_MAC, launched_always
from tests.api.test_ws_coding_jobs import named as named
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI


@pytest.mark.parametrize("path", PATHS)
def test_every_way_a_task_stops_ends_a_claude_code_job_on_the_mac(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock, path: str
) -> None:
    claude = {**ON_THE_MAC, "agent": "claude_code"}
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id, _ = launched_always(client, rpc, fake_openai, mac, claude)
        [task] = rpc.call("task.list", {"session_id": session})["tasks"]

        stop_on_the_mac(path, rpc, fake_openai, clock, mac, (session, task["id"], job_id))

        # Ended there once: no pass asks the Mac again.
        assert mac.asks_nothing_for(1.5), mac.strays
    [card] = rpc.call("coding_job.list", {"session_id": session})["cards"]
    assert card["state"] == "stopped"
