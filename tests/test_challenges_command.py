"""`atlas cloud-computer challenges` prints the profile's cloud computer's challenge counts by
day, site, kind and route, newest day first, with how many Atlas attempted, passed and handed
over, and never wakes the cloud computer to read them."""

from typing import Any

import httpx
import pytest

from atlas.challenges_command import print_challenges
from atlas.cli import main
from atlas.integrations.cloud_computer import CloudComputer
from atlas.integrations.machine_broker import Waking
from tests.fakes.fake_machine_broker import FakeMachineBroker

COUNTS: dict[str, Any] = {
    "days": {
        "2026-10-23": {"acme.com": {"captcha": 2}},
        "2026-10-24": {"www.linkedin.com": {"cloudflare": 4}},
    },
    "routes": {
        "cloud": {
            "2026-10-23": {"acme.com": {"captcha": 2}},
            "2026-10-24": {"www.linkedin.com": {"cloudflare": 3}},
        },
        "mac": {"2026-10-24": {"www.linkedin.com": {"cloudflare": 1}}},
    },
    "outcomes": {
        "cloud": {
            "2026-10-23": {"acme.com": {"captcha": {"attempted": 2, "passed": 1}}},
            "2026-10-24": {"www.linkedin.com": {"cloudflare": {"attempted": 3, "handed_over": 2}}},
        },
    },
}


class Machine:
    """The cloud computer's service as the engine reaches it, and its machine broker."""

    def __init__(self, counts: dict[str, Any]) -> None:
        self.counts = counts
        self.broker = FakeMachineBroker()
        self.down = False
        self.asked: list[str] = []

    def computer(self) -> CloudComputer:
        return CloudComputer(
            "http://cloud.test",
            "test-key",
            transport=httpx.MockTransport(self._respond),
            waker=self.broker,
        )

    def _respond(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request.url.path)
        if self.down:
            raise httpx.ConnectTimeout("No route to host", request=request)
        if request.url.path == "/challenges":
            return httpx.Response(200, json=self.counts)
        return httpx.Response(404, json={"detail": "Not Found"})


async def printed(computer: CloudComputer | None, capsys: pytest.CaptureFixture[str]) -> str:
    await print_challenges(computer)
    return capsys.readouterr().out


@pytest.mark.anyio
async def test_counts_and_outcomes_print_by_day_site_kind_and_route_newest_day_first(
    capsys: pytest.CaptureFixture[str],
) -> None:
    machine = Machine(COUNTS)

    out = await printed(machine.computer(), capsys)

    assert out.splitlines() == [
        "day         site              kind        route  count  attempted  passed  handed over",
        "2026-10-24  www.linkedin.com  cloudflare  cloud  3      3          0       2",
        "2026-10-24  www.linkedin.com  cloudflare  mac    1      0          0       0",
        "2026-10-23  acme.com          captcha     cloud  2      2          1       0",
    ]
    assert machine.broker.wakes == 0


@pytest.mark.anyio
async def test_counts_from_a_cloud_computer_before_routes_are_the_cloud_routes(
    capsys: pytest.CaptureFixture[str],
) -> None:
    machine = Machine({"days": {"2026-10-23": {"acme.com": {"refused": 1}}}})

    out = await printed(machine.computer(), capsys)

    assert out.splitlines()[1:] == [
        "2026-10-23  acme.com  refused  cloud  1      0          0       0"
    ]


@pytest.mark.anyio
async def test_no_challenges_yet_says_so(capsys: pytest.CaptureFixture[str]) -> None:
    out = await printed(Machine({"days": {}, "routes": {}}).computer(), capsys)

    assert out == "No challenges counted yet.\n"


@pytest.mark.anyio
async def test_an_asleep_cloud_computer_is_left_asleep_with_a_plain_answer(
    capsys: pytest.CaptureFixture[str],
) -> None:
    machine = Machine(COUNTS)
    machine.broker.state = Waking("sleeping")

    out = await printed(machine.computer(), capsys)

    assert out == (
        "The cloud computer is asleep; this read doesn't wake it. Try again while it's awake.\n"
    )
    assert machine.broker.wakes == 0
    assert machine.asked == []


@pytest.mark.anyio
async def test_a_cloud_computer_that_doesnt_answer_gets_a_plain_answer(
    capsys: pytest.CaptureFixture[str],
) -> None:
    machine = Machine(COUNTS)
    machine.down = True

    out = await printed(machine.computer(), capsys)

    assert out.startswith("Atlas's cloud computer isn't answering right now.")
    assert machine.broker.wakes == 0


def test_a_profile_with_no_cloud_computer_gets_a_plain_answer(
    capsys: pytest.CaptureFixture[str],
) -> None:
    main(["cloud-computer", "challenges"])

    assert capsys.readouterr().out == "This profile has no cloud computer.\n"
