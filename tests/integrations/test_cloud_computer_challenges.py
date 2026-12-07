"""The engine reads a cloud computer's challenge counts as every release from 0.1.10 on answers
them: by route, with what came of them."""

import httpx
import pytest

from atlas.integrations.cloud_computer import CloudComputer
from atlas.integrations.cloud_computer_challenges import ChallengeCount, challenge_counts

pytestmark = pytest.mark.anyio

DAY = "2026-12-04"
ANSWER: dict[str, object] = {
    "days": {DAY: {"https://portal.example": {"captcha": 3}}},
    "routes": {
        "cloud": {DAY: {"https://portal.example": {"captcha": 2}}},
        "mac": {DAY: {"https://portal.example": {"captcha": 1}}},
    },
    "outcomes": {"cloud": {DAY: {"https://portal.example": {"captcha": {"attempted": 2}}}}},
}


async def _counts(answer: dict[str, object]) -> list[ChallengeCount]:
    def answered(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=answer)

    computer = CloudComputer("http://cloud.test", "key", transport=httpx.MockTransport(answered))
    try:
        return await challenge_counts(computer)
    finally:
        await computer.aclose()


async def test_counts_are_read_by_route_with_what_came_of_them() -> None:
    counts = await _counts(ANSWER)

    assert sorted(counts, key=lambda count: count.route) == [
        ChallengeCount(DAY, "https://portal.example", "captcha", "cloud", 2, attempted=2),
        ChallengeCount(DAY, "https://portal.example", "captcha", "mac", 1),
    ]


async def test_a_cloud_computer_with_nothing_met_has_no_counts() -> None:
    assert await _counts({"days": {}, "routes": {}, "outcomes": {}}) == []
