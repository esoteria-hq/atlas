"""Routines on retired change sources pause visibly until the rep chooses replacement timing."""

import json
import time
from contextlib import closing

import pytest

from atlas.api.app import create_app
from atlas.store import routines
from atlas.store.db import connect
from tests.api.rep_client import rep_client
from tests.api.rpc import Json, Rpc, RpcError
from tests.fakes.fake_openai import FakeOpenAI
from tests.trace_command_cases import NOW
from tests.waits import HANG_GUARD


def _legacy(source: str, *, enabled: bool = True) -> str:
    with closing(connect()) as database:
        return routines.save(
            database,
            routine_id=None,
            name="Prepare Acme's next step",
            instruction="Prepare Acme's next step when its source changes.",
            schedule=None,
            timezone="UTC",
            enabled=enabled,
            next_at=None,
            now=NOW.timestamp(),
            max_delay_seconds=3600,
            trigger_json=json.dumps({"kind": "event", "source": source, "connection_id": "legacy"}),
        ).id


def _notice(rpc: Rpc) -> Json:
    until = time.monotonic() + HANG_GUARD
    while time.monotonic() < until:
        cards = rpc.call("execution.list")["cards"]
        if cards:
            return cards[0]
        time.sleep(0.02)
    raise AssertionError("a retired-source routine never explained why it stopped")


@pytest.mark.parametrize("source", ["business.changed", "device.file", "google.chat"])
def test_a_legacy_change_routine_pauses_with_one_routine_owned_card(
    fake_openai: FakeOpenAI, source: str
) -> None:
    identity = _legacy(source)
    for _ in range(2):
        with (
            rep_client(create_app(openai=fake_openai.client(), clock=lambda: NOW)) as client,
            client.websocket_connect("/ws") as socket,
        ):
            rpc = Rpc(socket)
            card = _notice(rpc)
            routine = next(
                item for item in rpc.call("routine.list")["routines"] if item["id"] == identity
            )
            assert routine["enabled"] is False and routine["trigger"]["kind"] == "event"
            assert routine["next_at"] is None
            assert card["routine_id"] == identity and card["needs_you"]
            assert "set time" in card["stuck_reason"]
            assert len(rpc.call("execution.list")["cards"]) == 1
            with pytest.raises(RpcError, match="set time"):
                rpc.call("routine.set", {"routine_id": identity, "enabled": True})
    assert fake_openai.requests == []


def test_choosing_a_set_time_settles_the_retired_source_card(fake_openai: FakeOpenAI) -> None:
    identity = _legacy("business.changed")
    with (
        rep_client(create_app(openai=fake_openai.client(), clock=lambda: NOW)) as client,
        client.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        card = _notice(rpc)
        saved = rpc.call(
            "routine.save",
            {
                "id": identity,
                "name": "Prepare Acme's next step",
                "instruction": "Prepare Acme's next step every Monday.",
                "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
                # An edit keeps the routine off unless it says to switch it on.
                "enabled": True,
            },
        )["routine"]
        assert saved["enabled"] and saved["trigger"]["cron"] == "0 9 * * 1"
        until = time.monotonic() + HANG_GUARD
        while rpc.call("execution.get", {"task_id": card["id"]})["card"]["needs_you"]:
            assert time.monotonic() < until
            time.sleep(0.02)
        assert rpc.call("execution.list")["cards"] == []
        assert fake_openai.requests == []
        fake_openai.reply("Prepared Acme's next step.")
        admitted = rpc.call("routine.run", {"routine_id": identity})
        until = time.monotonic() + HANG_GUARD
        while not fake_openai.requests:
            assert time.monotonic() < until
            time.sleep(0.02)
        assert admitted["status"] == "started"


@pytest.mark.parametrize("source", ["mail.changed", "slack.thread"])
def test_a_supported_change_routine_is_not_retired(fake_openai: FakeOpenAI, source: str) -> None:
    identity = _legacy(source)
    with (
        rep_client(create_app(openai=fake_openai.client(), clock=lambda: NOW)) as client,
        client.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        routine = next(
            item for item in rpc.call("routine.list")["routines"] if item["id"] == identity
        )
        assert routine["enabled"]
        assert rpc.call("execution.list")["cards"] == []
