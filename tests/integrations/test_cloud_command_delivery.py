"""Managed-command delivery uses the same durable identity after an interrupted reply."""

import json
from collections.abc import Awaitable, Callable
from itertools import pairwise

import httpx
import pytest

from atlas.integrations.cloud_computer import CloudComputer, CloudComputerError, NoAnswer
from atlas.integrations.cloud_computer_turns import waits_between_looks
from atlas.integrations.cloud_computer_types import Asker

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize(
    "failure_status", [None, 500, 503, httpx.ConnectError, httpx.ConnectTimeout]
)
@pytest.mark.parametrize("outcome", ["completed", "unknown"])
async def test_brief_service_loss_keeps_reading_the_same_managed_command_receipt(
    failure_status: int | type[httpx.TransportError] | None, outcome: str
) -> None:
    starts = 0
    polls = 0
    now = 0.0

    def server(request: httpx.Request) -> httpx.Response:
        nonlocal starts, polls
        if request.url.path == "/tasks/claim":
            return httpx.Response(200, json={})
        assert json.loads(request.content)["command_id"] == "surviving-command"
        if request.url.path == "/terminal/start":
            starts += 1
            return httpx.Response(200, json={"status": "running"})
        assert request.url.path == "/terminal/status"
        polls += 1
        if polls <= 2:
            if failure_status is None:
                raise httpx.RemoteProtocolError("Service restarted during receipt read")
            if not isinstance(failure_status, int):
                raise failure_status("Service socket is not listening yet")
            return httpx.Response(failure_status, json={"error": "Service restarting"})
        return httpx.Response(200, json={"status": outcome, "exit_code": 0, "output": "saved"})

    async def wait(seconds: float) -> None:
        nonlocal now
        now += seconds

    computer = CloudComputer(
        "http://cloud.test",
        "test-key",
        transport=httpx.MockTransport(server),
        wait=wait,
        clock=lambda: now,
    )
    try:
        if outcome == "unknown":
            with pytest.raises(NoAnswer):
                await computer.run("append once", 10, Asker("chat", "chat"), "surviving-command")
        else:
            result = await computer.run(
                "append once", 10, Asker("chat", "chat"), "surviving-command"
            )
            assert result.exit_code == 0
            assert result.output == "saved"
    finally:
        await computer.aclose()
    assert starts == 1
    assert polls == 3


@pytest.mark.parametrize(
    ("ends_at", "told_at"), [(0.015, 0.02), (0.1, 0.14), (0.4, 0.5), (0.9, 1.0), (7.2, 7.5)]
)
@pytest.mark.parametrize("receipts", [200, 503])
async def test_a_commands_end_is_looked_for_soon_then_every_half_second(
    ends_at: float, told_at: float, receipts: int
) -> None:
    now = 0.0
    looked: list[float] = []

    def server(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/terminal/start":
            return httpx.Response(200, json={"status": "running"})
        looked.append(now)
        if now < ends_at:
            return httpx.Response(receipts, json={"status": "running"})
        return httpx.Response(200, json={"status": "completed", "exit_code": 0, "output": "hi"})

    async def wait(seconds: float) -> None:
        nonlocal now
        now += seconds

    computer = CloudComputer(
        "http://cloud.test",
        "test-key",
        transport=httpx.MockTransport(server),
        wait=wait,
        clock=lambda: now,
    )
    try:
        result = await computer.run("echo hi", 60, Asker("chat", "chat"), "quick")
    finally:
        await computer.aclose()
    assert result.output == "hi"
    assert now == pytest.approx(told_at)
    assert len(looked) <= 5 + told_at / 0.5


@pytest.mark.parametrize("ask_takes", [0.015, 0.3, 0.9])
async def test_the_early_looks_never_push_back_the_steady_ones_by_more_than_one(
    ask_takes: float,
) -> None:
    clock = [0.0]
    looked: list[float] = []

    for wait in waits_between_looks(lambda: clock[0]):
        looked.append(clock[0] + wait)
        clock[0] = looked[-1] + ask_takes
        if clock[0] > 10:
            break

    steady = next(at for at in looked if at >= 0.5)
    assert steady <= 0.5 + ask_takes
    after = [at for at in looked if at >= steady]
    assert [later - at for at, later in pairwise(after)] == pytest.approx(
        [0.5 + ask_takes] * (len(after) - 1)
    )
    assert len(looked) - len(after) <= 4


@pytest.mark.parametrize("refusal", [None, 401, 403, 409])
async def test_receipt_read_failures_keep_the_deadline_and_execution_refusals(
    refusal: int | None,
) -> None:
    now = 0.0
    starts = 0
    polls = 0

    def server(request: httpx.Request) -> httpx.Response:
        nonlocal starts, polls
        if request.url.path == "/terminal/start":
            starts += 1
            return httpx.Response(200, json={"status": "running"})
        assert request.url.path == "/terminal/status"
        polls += 1
        if refusal is not None and polls == 2:
            return httpx.Response(refusal, json={"error": "Execution refused"})
        return httpx.Response(503, json={"error": "Receipt unavailable"})

    async def wait(seconds: float) -> None:
        nonlocal now
        now += seconds

    computer = CloudComputer(
        "http://cloud.test",
        "test-key",
        transport=httpx.MockTransport(server),
        wait=wait,
        clock=lambda: now,
    )
    try:
        with pytest.raises(CloudComputerError) as failure:
            await computer.run("append once", 1, Asker("chat", "chat"), "same-command")
        if refusal is None:
            assert isinstance(failure.value, NoAnswer)
            assert now == 76
        else:
            assert not isinstance(failure.value, NoAnswer)
            assert polls == 2
    finally:
        await computer.aclose()
    assert starts == 1


@pytest.mark.parametrize("failure_status", [None, 500, 502, 503])
async def test_lost_managed_start_reply_reconciles_the_same_command_identity(
    failure_status: int | None,
) -> None:
    delivered: list[httpx.Request] = []

    def server(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/tasks/claim":
            return httpx.Response(200, json={})
        assert request.url.path == "/terminal/start"
        delivered.append(request)
        if len(delivered) == 1:
            if failure_status is not None:
                return httpx.Response(failure_status, json={"error": "Delivery not confirmed"})
            raise httpx.RemoteProtocolError("Server disconnected without sending a response.")
        return httpx.Response(
            200,
            json={
                "command_id": "durable-inspection",
                "status": "completed",
                "exit_code": 0,
                "output": "five saved accounts",
            },
        )

    computer = CloudComputer("http://cloud.test", "test-key", transport=httpx.MockTransport(server))
    try:
        result = await computer.run(
            "inspect saved workbook",
            120,
            Asker("sales-chat", "chat", "sales-task", 3),
            command_id="durable-inspection",
        )
    finally:
        await computer.aclose()
    assert result.exit_code == 0
    assert result.output == "five saved accounts"
    assert len(delivered) == 2
    assert delivered[0].content == delivered[1].content


@pytest.mark.parametrize("managed", [False, True])
async def test_unmanaged_delivery_and_unknown_receipts_never_recreate_execution(
    managed: bool,
) -> None:
    delivered: list[httpx.Request] = []

    def server(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/tasks/claim":
            return httpx.Response(200, json={})
        delivered.append(request)
        if len(delivered) == 1:
            raise httpx.RemoteProtocolError("Lost reply")
        return httpx.Response(200, json={"status": "unknown", "output": "Executor restarted"})

    computer = CloudComputer("http://cloud.test", "test-key", transport=httpx.MockTransport(server))
    try:
        with pytest.raises(NoAnswer):
            await computer.run(
                "inspect saved workbook",
                10,
                Asker("sales-chat", "chat"),
                command_id="durable-inspection" if managed else None,
            )
    finally:
        await computer.aclose()
    assert len(delivered) == (2 if managed else 1)
    if managed:
        assert delivered[0].content == delivered[1].content


async def test_lost_delivery_and_receipt_polling_share_one_command_budget() -> None:
    now = 0.0
    deliveries = 0

    def server(request: httpx.Request) -> httpx.Response:
        nonlocal now, deliveries
        if request.url.path == "/terminal/start":
            deliveries += 1
            if deliveries == 1:
                now = 75
                raise httpx.RemoteProtocolError("Lost reply after transport allowance")
        return httpx.Response(200, json={"status": "running"})

    async def wait(seconds: float) -> None:
        nonlocal now
        now += seconds

    computer = CloudComputer(
        "http://cloud.test",
        "test-key",
        transport=httpx.MockTransport(server),
        clock=lambda: now,
        wait=wait,
    )
    try:
        with pytest.raises(NoAnswer):
            await computer.run("inspect", 1, Asker("sales-chat", "chat"), command_id="one")
    finally:
        await computer.aclose()
    assert deliveries == 2
    assert now <= 76


@pytest.mark.parametrize("path", ["/terminal/run", "/terminal/status"])
async def test_server_failure_never_claims_a_known_command_outcome(path: str) -> None:
    delivered: list[httpx.Request] = []

    def server(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/tasks/claim":
            return httpx.Response(200, json={})
        delivered.append(request)
        return httpx.Response(500, json={"error": "Executor reply unavailable"})

    computer = CloudComputer("http://cloud.test", "test-key", transport=httpx.MockTransport(server))
    try:
        with pytest.raises(NoAnswer):
            if path == "/terminal/run":
                await computer.run("make report", 10, Asker("sales-chat", "chat"))
            else:
                await computer.command_status("saved-report", Asker("sales-chat", "chat"))
    finally:
        await computer.aclose()
    assert len(delivered) == 1
    assert delivered[0].url.path == path


@pytest.mark.parametrize("failure_status", [500, 504])
async def test_unconfirmed_drag_is_uncertain_and_never_replayed(failure_status: int) -> None:
    delivered: list[httpx.Request] = []

    def server(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/tasks/claim":
            return httpx.Response(200, json={})
        delivered.append(request)
        return httpx.Response(failure_status, json={"error": "Lost after moving the card"})

    computer = CloudComputer("http://cloud.test", "test-key", transport=httpx.MockTransport(server))
    try:
        with pytest.raises(NoAnswer):
            await computer.drag(1, 2, Asker("chat", "chat", "task", 1))
    finally:
        await computer.aclose()
    assert len(delivered) == 1
    assert delivered[0].url.path == "/browser/drag"


type _Acting = Callable[[CloudComputer, Asker], Awaitable[object]]


async def _run_code(computer: CloudComputer, asker: Asker) -> object:
    return await computer.run_code("click()", asker)


async def _fill_from_a_password_manager(computer: CloudComputer, asker: Asker) -> object:
    return await computer.password_managers.fill("1password", 4, asker)


@pytest.mark.parametrize(
    ("path", "acting"),
    [
        ("/browser/run-code", _run_code),
        ("/browser/password-managers/fill", _fill_from_a_password_manager),
    ],
)
async def test_a_server_failure_after_a_page_script_or_a_password_fill_is_uncertain(
    path: str, acting: _Acting
) -> None:
    delivered: list[httpx.Request] = []

    def server(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/tasks/claim":
            return httpx.Response(200, json={})
        delivered.append(request)
        return httpx.Response(500, json={"error": "Lost after the page script clicked"})

    computer = CloudComputer("http://cloud.test", "test-key", transport=httpx.MockTransport(server))
    try:
        with pytest.raises(NoAnswer):
            await acting(computer, Asker("chat", "chat", "task", 1))
    finally:
        await computer.aclose()
    assert [each.url.path for each in delivered] == [path]
