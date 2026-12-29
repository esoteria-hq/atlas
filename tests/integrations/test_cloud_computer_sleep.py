"""Only an explicit undispatched sleep refusal permits a cloud action to be retried, and a start
of the cloud computer counts once however many wakes saw it."""

import httpx
import pytest

from atlas.integrations.cloud_computer import CloudComputer, CloudComputerError, NoAnswer
from atlas.integrations.cloud_computer_answers import Asleep, Unreachable
from atlas.integrations.cloud_computer_types import Asker
from atlas.integrations.machine_broker import Waking
from tests.fakes.fake_machine_broker import FakeMachineBroker

pytestmark = pytest.mark.anyio
URL = "https://example.com/done"
ASKER = Asker("sleep-client", "chat")


async def test_current_task_authority_is_sent_before_an_action_after_memory_wake() -> None:
    broker = FakeMachineBroker()
    identity = "a" * 32
    broker.answers(Waking("recovering", "Checking current work", identity))
    requests: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/machine/recovery":
            return httpx.Response(
                200,
                json={
                    "operation_id": identity,
                    "phase": "reconciling",
                    "task_ids": ["deleted-during-sleep"],
                },
            )
        if request.url.path == "/machine/reconcile":
            return httpx.Response(200, json={"phase": "awake"})
        return httpx.Response(200, json={"url": URL, "title": "Done", "snapshot": "Complete"})

    async def wait(_: float) -> None:
        return None

    computer = CloudComputer(
        "http://cloud.test",
        "test-key",
        transport=httpx.MockTransport(respond),
        waker=broker,
        wait=wait,
    )

    def current(ids: list[str]) -> list[dict[str, object]]:
        return [{"task_id": ids[0], "epoch": 0, "state": "deleted"}]

    computer.recovery_authority = current
    try:
        assert (await computer.click(21, ASKER)).url == URL
    finally:
        await computer.aclose()
    assert [request.url.path for request in requests] == [
        "/machine/recovery",
        "/machine/reconcile",
        "/browser/click",
    ]
    assert b'"state":"deleted"' in requests[1].content


async def test_a_sleep_refusal_wakes_and_dispatches_the_action_once() -> None:
    broker = FakeMachineBroker()
    attempted: list[str] = []
    dispatched: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        attempted.append(request.url.path)
        if len(attempted) == 1:
            return httpx.Response(
                503,
                json={"error": "Wake before working"},
                headers={"Atlas-Machine-State": "sleeping"},
            )
        dispatched.append(request.url.path)
        return httpx.Response(200, json={"url": URL, "title": "Done", "snapshot": "Complete"})

    computer = CloudComputer(
        "http://cloud.test", "test-key", transport=httpx.MockTransport(respond), waker=broker
    )
    try:
        page = await computer.click(21, ASKER)
    finally:
        await computer.aclose()

    assert page.url == URL
    assert attempted == ["/browser/click", "/browser/click"]
    assert dispatched == ["/browser/click"]
    assert broker.wakes == 2


@pytest.mark.parametrize("failure", ["server", "timeout"])
async def test_an_ambiguous_action_is_never_retried(failure: str) -> None:
    attempted: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        attempted.append(request.url.path)
        if failure == "timeout":
            raise httpx.ReadTimeout("Outcome unknown", request=request)
        return httpx.Response(503, json={"error": "Outcome unknown"})

    computer = CloudComputer(
        "http://cloud.test",
        "test-key",
        transport=httpx.MockTransport(respond),
        waker=FakeMachineBroker(),
    )
    try:
        with pytest.raises(NoAnswer):
            await computer.click(21, ASKER)
    finally:
        await computer.aclose()
    assert attempted == ["/browser/click"]


async def test_repeated_pre_dispatch_sleep_refusals_do_not_become_an_uncertain_action() -> None:
    attempted: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        attempted.append(request.url.path)
        return httpx.Response(
            503,
            json={"error": "Wake before working"},
            headers={"Atlas-Machine-State": "sleeping"},
        )

    computer = CloudComputer(
        "http://cloud.test",
        "test-key",
        transport=httpx.MockTransport(respond),
        waker=FakeMachineBroker(),
    )
    try:
        with pytest.raises(CloudComputerError, match="not dispatched") as error:
            await computer.click(21, ASKER)
        assert not isinstance(error.value, NoAnswer)
        assert attempted == ["/browser/click", "/browser/click"]
    finally:
        await computer.aclose()


async def test_command_receipt_read_does_not_claim_a_released_execution() -> None:
    requests: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request.url.path)
        if request.url.path == "/tasks/claim":
            return httpx.Response(409, json={"error": "Execution is released"})
        return httpx.Response(
            200,
            json={"command_id": "once", "status": "completed", "exit_code": 0, "output": "saved"},
        )

    computer = CloudComputer(
        "http://cloud.test", "test-key", transport=httpx.MockTransport(respond)
    )
    try:
        receipt = await computer.command_status("once", Asker("chat", "chat", "task", 2))
    finally:
        await computer.aclose()
    assert receipt["output"] == "saved"
    assert requests == ["/terminal/status"]


async def test_a_computer_that_stays_busy_returns_without_dispatching_an_action() -> None:
    now = 0.0
    actions = 0

    async def wait(seconds: float) -> None:
        nonlocal now
        now += seconds

    def respond(request: httpx.Request) -> httpx.Response:
        nonlocal actions
        actions += 1
        if actions > 500:
            return httpx.Response(500, json={"error": "The turn wait was not bounded"})
        return httpx.Response(423, json={"waiting": True})

    computer = CloudComputer(
        "http://cloud.test",
        "key",
        transport=httpx.MockTransport(respond),
        wait=wait,
        clock=lambda: now,
    )
    try:
        with pytest.raises(CloudComputerError, match="not dispatched") as error:
            await computer.click(21, ASKER)
        assert not isinstance(error.value, NoAnswer)
        assert now <= 120
    finally:
        await computer.aclose()


async def test_a_command_that_never_settles_preserves_its_receipt_and_is_not_restarted() -> None:
    now = 0.0
    starts = 0
    polls = 0

    async def wait(seconds: float) -> None:
        nonlocal now
        now += seconds

    def respond(request: httpx.Request) -> httpx.Response:
        nonlocal starts, polls
        if request.url.path == "/terminal/start":
            starts += 1
        if request.url.path == "/terminal/status":
            polls += 1
        return httpx.Response(
            200,
            json={
                "status": "unknown" if polls > 500 else "running",
                "output": "Unbounded receipt polling",
            },
        )

    computer = CloudComputer(
        "http://cloud.test",
        "key",
        transport=httpx.MockTransport(respond),
        wait=wait,
        clock=lambda: now,
    )
    try:
        with pytest.raises(NoAnswer):
            await computer.run("sleep 1", 1, ASKER, command_id="once")
        assert starts == 1
        assert now <= 76
        receipt = await computer.command_status("once", ASKER)
        assert receipt["status"] == "running"
    finally:
        await computer.aclose()


async def test_an_early_wake_and_the_step_that_waits_for_it_count_one_start() -> None:
    broker = FakeMachineBroker()
    broker.answers(Waking("starting"), Waking("starting"))

    async def wait(_: float) -> None:
        return None

    computer = CloudComputer(
        "http://cloud.test",
        "test-key",
        transport=httpx.MockTransport(lambda _: httpx.Response(200)),
        waker=broker,
        wait=wait,
    )
    try:
        await computer.wake_recovery.ahead("a link in the request")
        await computer.wake_recovery.awake(None)
    finally:
        await computer.aclose()

    assert computer.wake_recovery.starts == 1


async def test_unwoken_teaching_treats_sleeping_503_as_asleep_and_caches_sleep() -> None:
    broker = FakeMachineBroker()
    sleeping = True
    requests: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request.url.path)
        if sleeping:
            return httpx.Response(
                503,
                json={"error": "Wake before working"},
                headers={"Atlas-Machine-State": "sleeping"},
            )
        return httpx.Response(200, json={"status": "recording"})

    computer = CloudComputer(
        "http://cloud.test",
        "test-key",
        transport=httpx.MockTransport(respond),
        waker=broker,
    )
    try:
        with pytest.raises(Asleep):
            await computer.recordings.teaching("status", "task-1", 1, {"id": "rec-1"})
        with pytest.raises(Asleep):
            await computer.delete_task(Asker("client", "chat", "task-1", 1))
        assert requests == ["/screen/teaching/status"]

        sleeping = False
        await computer.wake_recovery.awake(None)
        answer = await computer.recordings.teaching("status", "task-1", 1, {"id": "rec-1"})
        assert answer == {"status": "recording"}
        assert requests == ["/screen/teaching/status", "/screen/teaching/status"]
    finally:
        await computer.aclose()


async def test_unwoken_call_without_waker_treats_sleeping_503_as_unreachable() -> None:
    def respond(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            503,
            json={"error": "Wake before working"},
            headers={"Atlas-Machine-State": "sleeping"},
        )

    computer = CloudComputer(
        "http://cloud.test",
        "test-key",
        transport=httpx.MockTransport(respond),
    )
    try:
        with pytest.raises(Unreachable) as caught:
            await computer.recordings.teaching("status", "task-1", 1, {"id": "rec-1"})
        assert not isinstance(caught.value, Asleep)
    finally:
        await computer.aclose()
