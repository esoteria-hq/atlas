"""Every request to the user's cloud computer names their time zone, so what it starts keeps
their clock."""

from pathlib import Path

import httpx
import pytest

from atlas.integrations.cloud_computer import CloudComputer
from atlas.integrations.cloud_computer_types import Asker

pytestmark = pytest.mark.anyio
ASKER = Asker("clock-session", "chat")
PAGE = {"url": "https://example.com", "title": "Example", "snapshot": "Example"}
RAN = {"exit_code": 0, "output": "", "timed_out": False, "stopped": False, "cut": False}


async def _zones_named() -> list[str | None]:
    heard: list[str | None] = []

    def respond(request: httpx.Request) -> httpx.Response:
        heard.append(request.headers.get("Atlas-Rep-Timezone"))
        return httpx.Response(200, json=RAN if request.url.path.startswith("/terminal") else PAGE)

    computer = CloudComputer(
        "http://cloud.test", "test-key", transport=httpx.MockTransport(respond)
    )
    try:
        await computer.navigate("https://example.com", ASKER)
        await computer.run("date", 10, ASKER)
    finally:
        await computer.aclose()
    return heard


async def test_every_request_names_the_reps_time_zone(isolated_home: Path) -> None:
    (isolated_home / "config.yaml").write_text("timezone: Asia/Tokyo\n")

    assert await _zones_named() == ["Asia/Tokyo", "Asia/Tokyo"]


async def test_no_zone_is_named_while_the_reps_is_unknown() -> None:
    assert await _zones_named() == [None, None]
