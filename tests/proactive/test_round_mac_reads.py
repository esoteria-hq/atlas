"""Round Mac app read hints, iMessage capability listing, and since-last-round Glances delta."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, cast

from atlas import config
from atlas.devices.devices import Devices
from atlas.harness import run_surface_text
from atlas.proactive import capability_details, round_messages
from atlas.store import glances, rounds, sessions, tasks


class _FakeDevice:
    def __init__(self, device_id: str, name: str) -> None:
        self.device_id = device_id
        self.name = name


class _FakeDevices:
    def __init__(self, connectors: dict[str, list[_FakeDevice]]) -> None:
        self._connectors = connectors

    def switched_on(self, connector: str) -> list[_FakeDevice]:
        return list(self._connectors.get(connector, ()))


def test_imessage_capability_lists_activity_and_conversation_tools() -> None:
    [product] = capability_details.products("imessage", "device", ())
    assert "ReadIMessageActivity" in product.reads
    assert "ListIMessageConversations" in product.reads
    assert "SearchIMessages" in product.reads
    assert "ReadIMessageConversation" in product.reads


def test_round_prompt_guides_mac_recency_scans() -> None:
    prompt = run_surface_text.ROUND_WORK
    assert "ReadIMessageActivity" in prompt
    assert "SearchIMessages(after=...)" in prompt
    assert "MacReadNotes(action='search', query='')" in prompt
    assert "SearchObsidian(after=...)" in prompt


def test_round_opening_includes_mac_scan_hints_and_glances_since_last_round(
    database_in_memory: Any,
) -> None:
    config.save_rep_timezone("UTC")
    base = datetime(2026, 10, 10, 10, 0, tzinfo=UTC)
    prev_at = (base - timedelta(hours=1)).timestamp()
    now_at = base.timestamp()

    sessions.create_session(database_in_memory, "s-prev", source="job", model="", now=prev_at)
    msg_id = sessions.add_message(
        database_in_memory, "s-prev", sessions.Message("user", "prev"), now=prev_at
    )
    prev_task = tasks.begin(
        database_in_memory,
        session_id="s-prev",
        message_id=msg_id,
        instruction="Previous round",
        trigger="round",
        toolset="round",
        owner="atlas",
        now=prev_at,
    )
    rounds.record(
        database_in_memory,
        "round:prev",
        prev_at,
        prev_task.id,
        prev_at,
        [],
    )

    glances.keep(
        database_in_memory,
        [
            glances.NewGlance(
                id="g-old",
                device_id="mac-1",
                taken_at=prev_at - 600,
                day="2026-10-10",
                app="Safari",
                bundle_id="com.apple.Safari",
                title="Old tab",
                url=None,
                text="Before the last round.",
            ),
            glances.NewGlance(
                id="g-new",
                device_id="mac-1",
                taken_at=prev_at + 1200,
                day="2026-10-10",
                app="Orca",
                bundle_id="ai.orca",
                title="PR #512",
                url=None,
                text="Need review on the new build.",
            ),
        ],
        now=now_at,
    )

    mac = _FakeDevice("mac-1", "User MacBook")
    devices = cast(
        Devices,
        _FakeDevices({"imessage": [mac], "apple_notes": [mac], "obsidian": [mac]}),
    )
    opening = round_messages.opening(database_in_memory, devices, now_at, now=now_at)

    assert "ReadIMessageActivity(after=...) or SearchIMessages(after=...)" in opening.text
    assert 'MacReadNotes(action="search", query="")' in opening.text
    assert "SearchObsidian(after=...)" in opening.text
    assert "Local Mac Glances since the last round" in opening.text
    delta_section = opening.text.split("Local Mac Glances since the last round", 1)[1].split(
        "\n\n", 1
    )[0]
    assert "Orca — PR #512: Need review on the new build." in delta_section
    assert "Old tab" not in delta_section
