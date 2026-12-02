"""The machine broker puts an idle cloud computer to sleep on its own; the engine hears it as it
happens and tells every chat that used the cloud computer, so no window says Ready for a computer
that is asleep (Grok Bot's server pushes its computer's run state on the live state it streams to
every window: ~/code/grok-re/static/wire-schema.txt:6629-6646, 6838-6846;
docs/adr/2026-11-10-the-cloud-computers-state-is-the-engines.md)."""

import pytest

from atlas.integrations.machine_broker import Waking
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Json, Rpc
from tests.api.test_ws_browser import PRICING, PRICING_SNAPSHOT
from tests.api.test_ws_browser_turns import updates
from tests.api.tool_runs import browse_heard
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import until


@pytest.fixture(autouse=True)
def named(fake_cloud_computer: FakeCloudComputer) -> None:
    name_cloud_computer()
    fake_cloud_computer.page(PRICING, title="Acme pricing", snapshot=PRICING_SNAPSHOT)


def test_a_chat_that_used_the_cloud_computer_hears_the_brokers_own_sleep(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session, events = browse_heard(
        fake_openai,
        rpc,
        "Open Acme's pricing",
        ToolCall("OpenUrl", {"url": PRICING}, call_id="call-1"),
    )
    told_ready = updates(events)[-1]
    heard: list[Json] = []

    fake_cloud_computer.broker.decides(Waking("sleeping"))

    def asleep() -> bool:
        heard.extend(updates([e for e in rpc.received() if e.get("session_id") == session]))
        return any(update["lifecycle"] == "sleeping" for update in heard)

    until(asleep)
    assert told_ready["lifecycle"] == "ready"
    assert heard[-1]["state"] == "sleeping"
