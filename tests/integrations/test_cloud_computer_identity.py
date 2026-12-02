"""Engine run kinds become the cloud computer's supported request identity at its boundary."""

import json

import httpx
import pytest

from atlas.integrations.cloud_computer import Asker, CloudComputer

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize("operation", ["claim_task", "revoke_task", "delete_task"])
@pytest.mark.parametrize("trigger", ["chat", "compose", "job", "event", "round"])
async def test_task_lifecycle_uses_the_cloud_computers_trigger(
    operation: str, trigger: str
) -> None:
    requests: list[dict[str, object]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(json.loads(request.content))
        return httpx.Response(200, json={})

    computer = CloudComputer("http://cloud.test", "test-key", transport=httpx.MockTransport(answer))
    try:
        await getattr(computer, operation)(Asker("session", trigger, "task", 2))
    finally:
        await computer.aclose()

    assert requests == [
        {
            "session_id": "session",
            "trigger": "job" if trigger == "round" else trigger,
            "task_id": "task",
            "epoch": 2,
        }
    ]


def test_round_browser_identity_is_background_work() -> None:
    assert Asker("session", "round", "task", 2).identity_fields() == {
        "session_id": "session",
        "trigger": "job",
        "task_id": "task",
        "epoch": 2,
    }
