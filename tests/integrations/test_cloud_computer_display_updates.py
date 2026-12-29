"""A visible cloud operation identifies its task so Screen replaces an older task's display."""

import httpx
import pytest

from atlas.api.computer_updates import computer_update
from atlas.integrations.cloud_computer import CloudComputer, CloudComputerError
from atlas.integrations.cloud_computer_types import Asker, ComputerUpdate

pytestmark = pytest.mark.anyio


async def test_a_protected_navigation_switches_display_without_exposing_the_page() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(409, json={"error": "Finish sign-in using Take over"})

    heard: list[ComputerUpdate] = []
    computer = CloudComputer(
        "http://cloud.test", "test-key", transport=httpx.MockTransport(respond)
    )
    computer.listen(lambda session, update: heard.append(update))
    try:
        with pytest.raises(CloudComputerError, match="Take over"):
            await computer.navigate(
                "https://example.com/login", Asker("chat", "chat", "login-task")
            )
    finally:
        await computer.aclose()

    assert computer_update(heard[-1]).task_id == "login-task"
    assert heard[-1].page_title is None and heard[-1].page_url is None
