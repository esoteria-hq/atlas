"""BoxStatus checks cloud computer readiness without launching Chrome or running shell commands."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing

import pytest

from atlas.computer_lifecycle import ComputerLifecycle
from atlas.integrations.cloud_computer import CloudComputer
from atlas.integrations.machine_broker import Waking
from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.tools import box_status as cc_tools
from atlas.tools.declarations import (
    ONLY_READS,
    declared_now,
    from_others,
    namespace_of,
    registered_names,
    schema_of,
)
from atlas.tools.offered_toolsets import drives_the_screen
from atlas.tools.registry import ToolContext, subagent_manifest
from atlas.tools.tool_context import ServiceContext
from atlas.tools.toolsets import TOOLSETS
from tests.fakes.fake_cloud_computer import ADDRESS, KEY, FakeCloudComputer

_REMINDER_PHRASES = (
    "This check is for you, not the user.",
    "Leave restore details and this check out of what you tell them.",
    "tell them once that it is still starting up and offer what you can do without it.",
)


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as db:
        yield db


def _context(
    db: sqlite3.Connection, computer: CloudComputer | None = None, session_id: str = "s-box"
) -> ToolContext:
    return ToolContext(
        session_id,
        MemoryStore(),
        db,
        services=ServiceContext(cloud_computer=computer),
    )


def test_box_status_registration_and_manifest_placement() -> None:
    assert "BoxStatus" in registered_names()
    assert namespace_of("BoxStatus") == "cloud-computer"
    assert not from_others("BoxStatus")
    decl = declared_now("BoxStatus")
    assert decl is not None
    assert decl.governance.effects == ONLY_READS
    assert decl.presentation.screen is None
    assert "BoxStatus" not in drives_the_screen()
    assert "BoxStatus" in TOOLSETS["chat"]
    assert "BoxStatus" in TOOLSETS["child"]
    assert "BoxStatus" in subagent_manifest("computerUse").gives
    assert "BoxStatus" in subagent_manifest("executor").gives
    assert "BoxStatus" not in subagent_manifest("userComputerUse").gives
    schema = schema_of("BoxStatus")
    assert schema is not None
    assert len(json.dumps(schema)) < 1_500


@pytest.mark.anyio
async def test_box_status_without_cloud_computer_reports_unavailable_with_private_reminder(
    database: sqlite3.Connection,
) -> None:
    raw = await cc_tools.box_status({}, _context(database, computer=None))
    result = json.loads(raw)

    assert result["status"] == "unavailable"
    assert result["ready"] is False
    for phrase in _REMINDER_PHRASES:
        assert phrase in result["note"]


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("broker_state", "broker_reason", "expected_status", "expected_ready"),
    [
        ("ready", "", "ready", True),
        ("recovering", "Restoring snapshot", "restoring", False),
        ("starting", "Booting instance", "starting", False),
        ("updating", "Applying update", "starting", False),
        ("sleeping", "", "starting", False),
        ("unavailable", "Host unreachable", "unavailable", False),
        ("out_of_hours", "Monthly limit reached", "unavailable", False),
    ],
)
async def test_box_status_reads_broker_lifecycle_without_waking_or_starting_browser(
    database: sqlite3.Connection,
    broker_state: ComputerLifecycle,
    broker_reason: str,
    expected_status: str,
    expected_ready: bool,
) -> None:
    fake = FakeCloudComputer()
    fake.broker.state = Waking(broker_state, broker_reason)
    client = fake.client()
    try:
        raw = await cc_tools.box_status({}, _context(database, computer=client))
    finally:
        await client.aclose()

    result = json.loads(raw)
    assert result["status"] == expected_status
    assert result["ready"] is expected_ready
    assert result["lifecycle"] == broker_state
    assert fake.broker.wakes == 0
    assert not any(r.path.startswith(("/browser/", "/terminal/")) for r in fake.requests)
    if expected_ready:
        assert "note" not in result
    else:
        for phrase in _REMINDER_PHRASES:
            assert phrase in result["note"]


@pytest.mark.anyio
async def test_box_status_direct_client_checks_readiness_without_browser_or_shell(
    database: sqlite3.Connection,
) -> None:
    fake = FakeCloudComputer()
    client = CloudComputer(ADDRESS, KEY, transport=fake, wait=fake.wait, waker=None)
    try:
        ready = json.loads(await cc_tools.box_status({}, _context(database, computer=client)))
        assert ready["status"] == "ready"
        assert ready["ready"] is True
        assert "note" not in ready

        fake.refuse_next("/storage", 503, "Still starting up.")
        starting = json.loads(await cc_tools.box_status({}, _context(database, computer=client)))
        assert starting["status"] == "starting"
        assert starting["ready"] is False
        assert "This check is for you, not the user." in starting["note"]

        fake.refuse_next("/storage", 500, "Unexpected status error.")
        unknown = json.loads(await cc_tools.box_status({}, _context(database, computer=client)))
        assert unknown["status"] == "unknown"
        assert unknown["ready"] is False
        assert "This check is for you, not the user." in unknown["note"]

        fake.down = True
        down = json.loads(await cc_tools.box_status({}, _context(database, computer=client)))
        assert down["status"] == "unavailable"
        assert down["ready"] is False
        assert "This check is for you, not the user." in down["note"]
    finally:
        await client.aclose()

    assert not any(r.path.startswith(("/browser/", "/terminal/")) for r in fake.requests)
