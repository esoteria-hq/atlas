"""A cloud computer still on the release before secrets for commands (until it next sleeps)
refuses a request carrying them unread; the command is asked again without them, so commands keep
working before that machine updates
(docs/adr/2026-11-02-the-cloud-computers-commands-get-the-users-secrets.md)."""

import json

import httpx
import pytest

from atlas.integrations.cloud_computer import CloudComputer
from atlas.integrations.cloud_computer_types import Asker

pytestmark = pytest.mark.anyio


async def test_a_release_without_secrets_runs_the_command_without_them() -> None:
    bodies: list[dict[str, object]] = []

    def server(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/tasks/claim":
            return httpx.Response(200, json={})
        body = json.loads(request.content)
        bodies.append(body)
        if "secrets" in body:
            unknown = {"type": "extra_forbidden", "loc": ["body", "secrets"], "msg": "Extra"}
            return httpx.Response(422, json={"detail": [unknown]})
        return httpx.Response(
            200, json={"exit_code": 0, "output": "ran", "timed_out": False, "stopped": False}
        )

    computer = CloudComputer("http://cloud.test", "test-key", transport=httpx.MockTransport(server))
    try:
        result = await computer.run(
            "ls", 10, Asker("chat", "chat"), secrets={"STRIPE_API_KEY": "sk_live_value_123"}
        )
    finally:
        await computer.aclose()

    assert result.output == "ran"
    assert [("secrets" in body) for body in bodies] == [True, False]
