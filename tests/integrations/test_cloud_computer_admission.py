"""Computer admission refuses undispatched work with a safe, accurate reason."""

import asyncio
import json
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import httpx
import pytest

from atlas.integrations.cloud_computer import CloudComputer, CloudComputerError, NoAnswer
from atlas.integrations.cloud_computer_types import Asker
from atlas.integrations.machine_broker import MachineBroker
from tests.fakes.unix_server import short_dir

pytestmark = pytest.mark.anyio


async def test_missing_usage_is_not_reported_as_missing_pricing() -> None:
    requests: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request.url.path)
        return httpx.Response(200, json={})

    with short_dir() as directory:
        computer = CloudComputer(
            "http://cloud.test",
            "test-key",
            transport=httpx.MockTransport(respond),
            waker=MachineBroker(directory / "missing.sock"),
        )
        computer.account(lambda _: None)
        try:
            with pytest.raises(CloudComputerError, match="usage.*unavailable") as failed:
                await computer.click(21, Asker("admission", "chat"))
            assert not isinstance(failed.value, NoAnswer)
            assert "pricing" not in str(failed.value).lower()
            assert requests == []
            assert await computer.runtime_usage() is None
        finally:
            await computer.aclose()


@asynccontextmanager
async def usage_broker(answer: object) -> AsyncGenerator[MachineBroker]:
    async def respond(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        request = json.loads(await reader.readline())
        try:
            reply = answer if request["op"] == "usage" else {"state": "ready"}
            writer.write(json.dumps(reply).encode() + b"\n")
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    with short_dir() as directory:
        socket = directory / "broker.sock"
        server = await asyncio.start_unix_server(respond, path=socket)
        async with server:
            yield MachineBroker(socket)


@pytest.mark.parametrize(
    "answer",
    [
        [],
        {"machine_id": "test"},
        {
            "machine_id": "test",
            "seconds": "private-sentinel",
            "hour_usd": 1,
            "pricing_configured": True,
        },
        {"machine_id": "test", "seconds": -1, "hour_usd": 1, "pricing_configured": True},
        {"machine_id": "test", "seconds": 0, "hour_usd": float("nan"), "pricing_configured": True},
        {"machine_id": "test", "seconds": 0, "hour_usd": 1, "pricing_configured": "false"},
    ],
)
async def test_incompatible_usage_refuses_input_without_exposing_payload(answer: object) -> None:
    requests: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request.url.path)
        return httpx.Response(200, json={})

    async with usage_broker(answer) as broker:
        computer = CloudComputer(
            "http://cloud.test", "test-key", transport=httpx.MockTransport(respond), waker=broker
        )
        computer.account(lambda _: None)
        try:
            with pytest.raises(CloudComputerError, match="usage.*incompatible") as failed:
                await computer.click(21, Asker("admission", "chat"))
            assert "private-sentinel" not in str(failed.value)
            assert not isinstance(failed.value, NoAnswer)
            assert requests == []
            assert await computer.runtime_usage() is None
        finally:
            await computer.aclose()


async def test_pricing_is_checked_again_inside_and_beyond_the_wake_cache() -> None:
    answer = {"machine_id": "test", "seconds": 0, "hour_usd": 0, "pricing_configured": True}
    now = 0.0
    requests: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request.url.path)
        return httpx.Response(
            200, json={"url": "https://example.com", "title": "Example", "snapshot": "Ready"}
        )

    async with usage_broker(answer) as broker:
        computer = CloudComputer(
            "http://cloud.test",
            "test-key",
            transport=httpx.MockTransport(respond),
            waker=broker,
            clock=lambda: now,
        )
        computer.account(lambda _: None)
        try:
            await computer.click(21, Asker("admission", "chat"))
            answer["pricing_configured"] = False
            for moment in (30.0, 61.0):
                now = moment
                with pytest.raises(CloudComputerError, match="pricing.*unavailable"):
                    await computer.click(21, Asker("admission", "chat"))
            assert requests == ["/browser/click"]
            answer["pricing_configured"] = True
            await computer.click(21, Asker("admission", "chat"))
            assert requests == ["/browser/click", "/browser/click"]
        finally:
            await computer.aclose()


async def test_cloud_work_exposes_private_phase_durations_without_page_or_key_values(
    caplog: pytest.LogCaptureFixture,
) -> None:
    from atlas.integrations.machine_broker import Waking
    from tests.fakes.fake_machine_broker import FakeMachineBroker

    now = 0.0
    broker = FakeMachineBroker()
    broker.answers(Waking("starting"))
    caplog.set_level(logging.INFO)

    async def wait(seconds: float) -> None:
        nonlocal now
        now += seconds

    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "url": "https://private-page.invalid/account",
                "title": "Private page sentinel",
                "snapshot": "Ready",
            },
        )

    computer = CloudComputer(
        "http://cloud.test",
        "private-key-sentinel",
        transport=httpx.MockTransport(respond),
        waker=broker,
        wait=wait,
        clock=lambda: now,
    )
    computer.account(lambda _: None)
    try:
        await computer.click(21, Asker("timing", "chat"))
    finally:
        await computer.aclose()
    recorded = [
        json.loads(record.getMessage().removeprefix("cloud_computer_phase "))
        for record in caplog.records
        if record.getMessage().startswith("cloud_computer_phase ")
    ]
    assert {row["phase"] for row in recorded} >= {"admission", "readiness", "dispatch"}
    assert next(row["elapsed_seconds"] for row in recorded if row["phase"] == "readiness") == 2.0
    assert all(row["outcome"] == "returned" for row in recorded)
    assert "private-page.invalid" not in json.dumps(recorded)
    assert "private-key-sentinel" not in json.dumps(recorded)
