"""The desktop tells the engine the user is typing in a chat that used the cloud computer, and
the engine decides whether to wake it ahead and answers what it did and why, as Grok Bot's server
answers its app's presence reports (`intent_action`, `intent_reason`;
docs/adr/2026-11-10-the-cloud-computers-state-is-the-engines.md)."""

import time

import pytest

from atlas.integrations.machine_broker import ComputerUsage, UsageUnavailable, Waking
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Json, Rpc
from tests.api.test_ws_browser import PRICING, PRICING_SNAPSHOT
from tests.api.test_ws_browser_turns import updates
from tests.api.tool_runs import browse_heard
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.holds import Hold
from tests.waits import HANG_GUARD


@pytest.fixture(autouse=True)
def named(fake_cloud_computer: FakeCloudComputer) -> None:
    name_cloud_computer()
    fake_cloud_computer.page(PRICING, title="Acme pricing", snapshot=PRICING_SNAPSHOT)


def used_it(fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer) -> str:
    """A chat whose Subagent browsed on the cloud computer a while ago, long enough that the
    engine no longer knows it awake."""
    session, _ = browse_heard(
        fake_openai,
        rpc,
        "Open Acme's pricing",
        ToolCall("OpenUrl", {"url": PRICING}, call_id="call-1"),
    )
    fake_cloud_computer.now += 61
    return session


def typing(rpc: Rpc, session: str) -> Json:
    return rpc.call("computer.presence", {"session_id": session, "intent": "typing"})


def test_typing_in_a_chat_that_used_the_cloud_computer_wakes_it_early(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session = used_it(fake_openai, rpc, fake_cloud_computer)
    fake_cloud_computer.broker.answers(Waking("starting"))
    woken = fake_cloud_computer.broker.wakes

    answer = typing(rpc, session)

    assert answer == {"action": "woken", "reason": "starting"}
    assert fake_cloud_computer.broker.wakes == woken + 1
    assert fake_cloud_computer.broker.reasons[-1] == "presence typing"


def test_a_cloud_computer_already_awake_is_left_as_it_is(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    """The broker answers ready to the wake: nothing was started."""
    session = used_it(fake_openai, rpc, fake_cloud_computer)

    assert typing(rpc, session) == {"action": "none", "reason": "awake"}


def test_a_cloud_computer_the_engine_knows_awake_isnt_asked_to_wake(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session = used_it(fake_openai, rpc, fake_cloud_computer)
    fake_cloud_computer.now -= 61  # it answered work just now
    woken = fake_cloud_computer.broker.wakes

    assert typing(rpc, session) == {"action": "none", "reason": "awake"}
    assert fake_cloud_computer.broker.wakes == woken


def test_a_chat_that_never_used_the_cloud_computer_wakes_nothing(
    rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session = rpc.call("session.create")["session_id"]

    assert typing(rpc, session) == {"action": "none", "reason": "unused"}
    assert fake_cloud_computer.broker.wakes == 0


def test_a_report_within_a_minute_of_the_last_asks_nothing_again(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    """A report lasts a minute (Grok Bot's typing lifetime), so another window's report inside it
    leaves the broker alone; one after it asks again."""
    session = used_it(fake_openai, rpc, fake_cloud_computer)
    typing(rpc, session)
    woken = fake_cloud_computer.broker.wakes

    fake_cloud_computer.now += 30
    assert typing(rpc, session) == {"action": "none", "reason": "too_soon"}
    assert fake_cloud_computer.broker.wakes == woken

    fake_cloud_computer.now += 31
    assert typing(rpc, session) == {"action": "none", "reason": "awake"}
    assert fake_cloud_computer.broker.wakes == woken + 1


def test_a_report_within_a_minute_of_a_refusal_says_the_refusal_again(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    """The computer still isn't awake, and still can't be woken: "too soon" would hide that. The
    broker isn't asked again inside the minute."""
    session = used_it(fake_openai, rpc, fake_cloud_computer)
    fake_cloud_computer.broker.meter = ComputerUsage(
        "local-test-computer", 720_000, 0.1, True, out_of_hours=True
    )
    woken = fake_cloud_computer.broker.wakes
    assert typing(rpc, session) == {"action": "refused", "reason": "out_of_hours"}

    fake_cloud_computer.now += 30
    assert typing(rpc, session) == {"action": "refused", "reason": "out_of_hours"}
    assert fake_cloud_computer.broker.wakes == woken


def test_a_report_within_a_minute_of_a_wake_that_broke_says_it_is_unavailable(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session = used_it(fake_openai, rpc, fake_cloud_computer)
    fake_cloud_computer.broker.breaks = True
    assert typing(rpc, session) == {"action": "refused", "reason": "unavailable"}

    fake_cloud_computer.now += 30
    assert typing(rpc, session) == {"action": "refused", "reason": "unavailable"}


def test_a_report_within_a_minute_of_a_start_that_failed_says_it_is_unavailable(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    """The last report woke it, but that start ended without the computer awake."""
    session = used_it(fake_openai, rpc, fake_cloud_computer)
    fake_cloud_computer.broker.answers(Waking("starting"))
    fake_cloud_computer.broker.state = Waking("unavailable", "AWS refused.")
    assert typing(rpc, session) == {"action": "woken", "reason": "starting"}
    heard: list[Json] = []
    deadline = time.monotonic() + HANG_GUARD
    while [update["lifecycle"] for update in heard][-1:] != ["unavailable"]:
        assert time.monotonic() < deadline, f"heard only {heard}"
        heard.extend(updates(rpc.received()))
        time.sleep(0.02)

    fake_cloud_computer.now += 30
    assert typing(rpc, session) == {"action": "refused", "reason": "unavailable"}


def test_a_report_while_an_early_wake_is_under_way_says_so(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session = used_it(fake_openai, rpc, fake_cloud_computer)
    fake_cloud_computer.broker.answers(Waking("starting"))
    fake_cloud_computer.wait_hold = Hold()
    assert typing(rpc, session) == {"action": "woken", "reason": "starting"}
    fake_cloud_computer.wait_hold.wait_reached()
    woken = fake_cloud_computer.broker.wakes

    fake_cloud_computer.now += 61
    answer = typing(rpc, session)

    fake_cloud_computer.wait_hold.release()
    assert answer == {"action": "in_flight", "reason": "starting"}
    assert fake_cloud_computer.broker.wakes == woken


@pytest.mark.parametrize(
    ("meter", "answer"),
    [
        (
            ComputerUsage("local-test-computer", 720_000, 0.1, True, out_of_hours=True),
            {"action": "refused", "reason": "out_of_hours"},
        ),
        (
            ComputerUsage("local-test-computer", 0, 0, pricing_configured=False),
            {"action": "refused", "reason": "unavailable"},
        ),
        (UsageUnavailable("unavailable"), {"action": "refused", "reason": "unavailable"}),
    ],
    ids=["hours used", "pricing unset", "usage unknown"],
)
def test_a_wake_the_months_hours_or_pricing_refuse_wakes_nothing(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    meter: ComputerUsage | UsageUnavailable,
    answer: Json,
) -> None:
    session = used_it(fake_openai, rpc, fake_cloud_computer)
    fake_cloud_computer.broker.meter = meter
    woken = fake_cloud_computer.broker.wakes

    assert typing(rpc, session) == answer
    assert fake_cloud_computer.broker.wakes == woken


@pytest.mark.parametrize(
    ("waking", "answer"),
    [
        (Waking("out_of_hours", "Out of hours."), {"action": "refused", "reason": "out_of_hours"}),
        (Waking("unavailable", "AWS refused."), {"action": "refused", "reason": "unavailable"}),
    ],
    ids=["hours used", "can't start"],
)
def test_a_wake_the_broker_refuses_says_why(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    waking: Waking,
    answer: Json,
) -> None:
    session = used_it(fake_openai, rpc, fake_cloud_computer)
    fake_cloud_computer.broker.answers(waking)

    assert typing(rpc, session) == answer


def test_a_wake_that_breaks_is_refused_and_fails_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session = used_it(fake_openai, rpc, fake_cloud_computer)
    fake_cloud_computer.broker.breaks = True

    assert typing(rpc, session) == {"action": "refused", "reason": "unavailable"}


def test_a_wake_ahead_that_starts_the_cloud_computer_tells_the_chats_window_at_once(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    """Its window shows the start from the early wake, not once a step's own wake asks, and
    hears it ready as the start ends."""
    session = used_it(fake_openai, rpc, fake_cloud_computer)
    fake_cloud_computer.broker.answers(Waking("starting"))

    typing(rpc, session)

    heard: list[Json] = []
    deadline = time.monotonic() + HANG_GUARD
    while [update["lifecycle"] for update in heard][-1:] != ["ready"]:
        assert time.monotonic() < deadline, f"heard only {heard}"
        heard.extend(updates(rpc.received()))
        time.sleep(0.02)
    assert [(update["state"], update["lifecycle"]) for update in heard] == [
        ("starting", "starting"),
        ("ready", "ready"),
    ]
