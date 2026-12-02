"""A visible cloud operation identifies its task so Screen replaces an older task's display."""

import httpx
import pytest

from atlas.api.computer_updates import computer_update
from atlas.integrations.cloud_computer import CloudComputer, CloudComputerError
from atlas.integrations.cloud_computer_types import Asker, ComputerUpdate

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize("native", [False, True])
async def test_a_visible_operation_announces_its_owned_display(native: bool) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"status": "running"}
            if native
            else {"url": "https://example.com", "title": "Example", "snapshot": "Example"},
        )

    heard: list[ComputerUpdate] = []
    computer = CloudComputer(
        "http://cloud.test", "test-key", transport=httpx.MockTransport(respond)
    )
    computer.listen(lambda session, update: heard.append(update))
    try:
        asker = Asker("display-session", "chat", "new-task", 0)
        if native:
            await computer.computer("open", {"app": "editor", "path": "work/check.txt"}, asker)
        else:
            await computer.navigate("https://example.com", asker)
    finally:
        await computer.aclose()

    assert computer_update(heard[-1]).task_id == "new-task"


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
