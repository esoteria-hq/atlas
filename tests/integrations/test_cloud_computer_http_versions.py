"""The engine works with cloud computers from the first public release on, and a cloud computer
is released as the same Atlas version as the engine."""

import tomllib
from pathlib import Path

import httpx
import pytest

from atlas import __version__
from atlas.integrations.cloud_computer import Asker, CloudComputer
from atlas.integrations.cloud_computer_answers import CloudComputerError
from atlas.integrations.cloud_computer_wire import wire

pytestmark = pytest.mark.anyio

ASKER = Asker("session", "chat", "task", 1)


async def _claim_from(headers: dict[str, str]) -> None:
    def answer(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={}, headers=headers)

    computer = CloudComputer("http://cloud.test", "test-key", transport=httpx.MockTransport(answer))
    try:
        await computer.claim_task(ASKER)
    finally:
        await computer.aclose()


@pytest.mark.parametrize("named", [{}, {"x-atlas-cloud-computer-version": "0.1.10"}])
async def test_a_cloud_computer_from_the_first_public_release_on_is_used(
    named: dict[str, str],
) -> None:
    await _claim_from(named)


@pytest.mark.parametrize("version", ["0.1.9", "soon"])
async def test_an_older_cloud_computer_is_refused_with_word_to_update_it(version: str) -> None:
    with pytest.raises(CloudComputerError) as refused:
        await _claim_from({wire()["version_header"]: version})

    assert str(refused.value) == (
        f"This cloud computer runs Atlas {version}, and Atlas works only with cloud computers on "
        "0.1.10 or newer. Restart the cloud computer to bring it up to date; on a Self-hosted "
        "Atlas, run the installer again."
    )


def test_the_cloud_computer_is_released_as_the_engines_version() -> None:
    project = Path(__file__).resolve().parents[2] / "cloud_computer" / "pyproject.toml"
    assert tomllib.loads(project.read_text())["project"]["version"] == __version__
