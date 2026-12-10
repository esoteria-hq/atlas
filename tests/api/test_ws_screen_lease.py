"""Foreground full-desktop session grant card (`screen_control.lease`), chat-only gate,
card-triggered lease suspension/resumption, and `screen.aborted` handling over WS /device."""

from collections.abc import Iterator
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.api.approval_cards import ApprovalDesk
from atlas.api.card_publications import CardPublications
from atlas.api.contracts.device import DeviceScreenAborted
from atlas.devices.devices import Devices
from atlas.memory.store import MemoryStore
from atlas.store import action_reviews, approvals, sessions, tasks
from atlas.store.db import connect, transaction
from atlas.tools import screen_lease
from atlas.tools.action_decision.decision import Refused, WaitsOnCard
from atlas.tools.tool_context import RunContext, ServiceContext, ToolContext
from tests.api.fake_mac import FakeMac, mac_on_the_line
from tests.api.rpc import Rpc, RpcError
from tests.fakes.clock import MovableClock
from tests.waits import until

type Json = dict[str, Any]


@pytest.fixture
def live_handles(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, Any]]:
    handles: dict[str, Any] = {}
    original_init = ApprovalDesk.__init__

    def capture(self: ApprovalDesk, *args: Any, **kwargs: Any) -> None:
        original_init(self, *args, **kwargs)
        handles["desk"] = self
        handles["publications"] = args[1]
        handles["devices"] = args[2]

    monkeypatch.setattr(ApprovalDesk, "__init__", capture)
    yield handles


def _make_task(
    database: Any,
    session_id: str,
    *,
    trigger: str = "chat",
    toolset: str = "chat",
    status: str = "waiting",
) -> tasks.Task:
    if database.execute("SELECT 1 FROM sessions WHERE id=?", (session_id,)).fetchone() is None:
        sessions.create_session(database, session_id, source="chat", model="gpt-6-luna", now=100.0)
    message_id = sessions.add_message(
        database, session_id, sessions.Message(role="user", content="Do it on screen"), now=100.0
    )
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=message_id,
        instruction="Do it on screen",
        trigger=trigger,
        toolset=toolset,
        owner="test",
        now=100.0,
    )
    if status != "running":
        with transaction(database):
            database.execute(
                "UPDATE tasks SET status=?, wait_reason='approval' WHERE id=?",
                (status, task.id),
            )
    found = tasks.find(database, task.id)
    assert found is not None
    return found


def _context(
    database: Any,
    task: tasks.Task,
    devices: Devices,
    clock: MovableClock,
) -> ToolContext:
    return ToolContext(
        session_id=task.session_id,
        memory=MemoryStore(clock=clock),
        database=database,
        clock=clock,
        services=ServiceContext(devices=devices),
        run_state=RunContext(task=task, trigger=task.trigger, tool_call_id="call-screen-1"),
    )


def _grant_lease(
    rpc: Rpc,
    mac: FakeMac,
    devices: Devices,
    session: str,
    clock: MovableClock,
) -> tuple[tasks.Task, str, str]:
    with closing(connect()) as db:
        chat_task = _make_task(db, session)
        result = screen_lease.ensure_lease(
            "LookAtComputerScreen", {}, _context(db, chat_task, devices, clock)
        )
        assert isinstance(result, WaitsOnCard)
        assert result.card_id is not None
        card_id = result.card_id
    rpc.call("approval.decide", {"approval_id": card_id, "decision": "approve"})
    start_ask = mac.next_ask()
    assert start_ask["method"] == "screen.lease_start"
    lease_id = str(start_ask["params"]["lease_id"])
    mac.answer(
        start_ask,
        {"lease_id": lease_id, "active": True, "suspended": False, "expires_at": 9999.0},
    )
    until(lambda: devices.screen_leases.active_for_task(chat_task.id) is not None)
    return chat_task, card_id, lease_id


def test_screen_lease_card_copy_click_only_and_no_always_allow(
    live_handles: dict[str, Any], client: TestClient, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    devices: Devices = live_handles["devices"]

    with mac_on_the_line(client, "mac_screen_control", device_id="mac-screen-1") as mac:
        with closing(connect()) as db:
            chat_task = _make_task(db, session)
            result = screen_lease.ensure_lease(
                "LookAtComputerScreen", {}, _context(db, chat_task, devices, clock)
            )
            assert isinstance(result, WaitsOnCard)
            assert result.card_id is not None
            lease_card_id = result.card_id

        cards = [c for c in rpc.call("approval.list")["cards"] if c["id"] == lease_card_id]
        assert len(cards) == 1
        card = cards[0]
        assert card["kind"] == "screen_control.lease"
        assert card["heading"] == "Let Atlas control your screen for this task?"
        assert "Cmd+Shift+Escape" in card["summary"]
        assert card["always_allow"] is False
        assert card["click_only"] is True
        assert card["body"] == {
            "kind": "screen_control.lease",
            "screen_control": {
                "shortcut": "Cmd+Shift+Escape",
                "device_name": "Rowan's MacBook Pro",
            },
        }

        with pytest.raises(RpcError, match="needs a click"):
            rpc.call(
                "approval.decide",
                {"approval_id": lease_card_id, "decision": "approve", "by": "spoken"},
            )
        with pytest.raises(RpcError):
            rpc.call(
                "approval.decide",
                {"approval_id": lease_card_id, "decision": "always_allow"},
            )

        rpc.call("approval.decide", {"approval_id": lease_card_id, "decision": "approve"})
        start_ask = mac.next_ask()
        lease_id = start_ask["params"]["lease_id"]
        mac.answer(
            start_ask,
            {"lease_id": lease_id, "active": True, "suspended": False, "expires_at": 9999.0},
        )
        until(lambda: devices.screen_leases.active_for_task(chat_task.id) is not None)
        with closing(connect()) as db:
            assert (
                screen_lease.ensure_lease(
                    "LookAtComputerScreen", {}, _context(db, chat_task, devices, clock)
                )
                is None
            )


def test_screen_lease_suspends_on_card_open_resumes_and_handles_device_abort(
    live_handles: dict[str, Any], client: TestClient, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    devices: Devices = live_handles["devices"]
    publications: CardPublications = live_handles["publications"]

    with mac_on_the_line(client, "mac_screen_control", device_id="mac-screen-1b") as mac:
        chat_task, _, lease_id = _grant_lease(rpc, mac, devices, session, clock)

        with closing(connect()) as db:
            other = approvals.create_card(
                db,
                session_id=session,
                tool_call_id="call-floor-1",
                connection_id=None,
                account="Your Mac",
                kind="auto_review.action",
                payload={
                    "tool": "ClickComputerScreen",
                    "arguments": {"x": 100, "y": 100},
                    "reason": "Targets Delete button.",
                    "rule": None,
                    "review_failed": False,
                },
                summary="Click Delete",
                now=clock().timestamp(),
            )
            action_reviews.bind(db, other.id, chat_task)
        mac.socket.portal.call(publications.request, other.id)

        suspend_ask = mac.next_ask()
        assert suspend_ask["method"] == "screen.lease_suspend"
        assert suspend_ask["params"]["lease_id"] == lease_id
        mac.answer(
            suspend_ask,
            {"lease_id": lease_id, "active": True, "suspended": True, "expires_at": 9999.0},
        )

        rpc.call("approval.decide", {"approval_id": other.id, "decision": "dismiss"})
        resume_ask = mac.next_ask()
        assert resume_ask["method"] == "screen.lease_resume"
        assert resume_ask["params"]["lease_id"] == lease_id
        mac.answer(
            resume_ask,
            {"lease_id": lease_id, "active": True, "suspended": False, "expires_at": 9999.0},
        )

        mac.socket.send_json(
            DeviceScreenAborted(
                type="screen.aborted", lease_id=lease_id, reason="hotkey"
            ).model_dump()
        )
        until(lambda: devices.screen_leases.aborted_reason(chat_task.id) == "hotkey")
        assert devices.screen_leases.active_for_task(chat_task.id) is None

        with closing(connect()) as db:
            after_abort = screen_lease.ensure_lease(
                "ClickComputerScreen", {}, _context(db, chat_task, devices, clock)
            )
            assert isinstance(after_abort, Refused)
            assert "stopped" in after_abort.output


def test_screen_lease_deny_refuses_subsequent_attempts_in_same_request(
    live_handles: dict[str, Any], client: TestClient, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    devices: Devices = live_handles["devices"]

    with mac_on_the_line(client, "mac_screen_control", device_id="mac-screen-2"):
        with closing(connect()) as db:
            chat_task = _make_task(db, session)
            first = screen_lease.ensure_lease(
                "LookAtComputerScreen", {}, _context(db, chat_task, devices, clock)
            )
            assert isinstance(first, WaitsOnCard)
            assert first.card_id is not None

        rpc.call("approval.decide", {"approval_id": first.card_id, "decision": "dismiss"})

        with closing(connect()) as db:
            second = screen_lease.ensure_lease(
                "LookAtComputerScreen", {}, _context(db, chat_task, devices, clock)
            )
            assert isinstance(second, Refused)
            assert "didn't allow" in second.output


@pytest.mark.parametrize(
    ("source", "trigger", "toolset"),
    [
        ("job", "job", "routine"),
        ("event", "event", "wake_up"),
        ("round", "round", "round"),
    ],
    ids=["routine", "wake_up", "round"],
)
def test_screen_lease_is_refused_outside_user_chat_runs(
    live_handles: dict[str, Any],
    client: TestClient,
    clock: MovableClock,
    source: sessions.Source,
    trigger: str,
    toolset: str,
) -> None:
    devices: Devices = live_handles["devices"]

    with (
        mac_on_the_line(client, "mac_screen_control", device_id="mac-screen-3"),
        closing(connect()) as db,
    ):
        session_id = f"session-{trigger}"
        sessions.create_session(db, session_id, source=source, model="gpt-6-luna", now=100.0)
        task = _make_task(db, session_id, trigger=trigger, toolset=toolset)
        result = screen_lease.ensure_lease(
            "LookAtComputerScreen", {}, _context(db, task, devices, clock)
        )
        assert isinstance(result, Refused)
        assert "routines, Wake-ups, or Rounds" in result.output
        count = db.execute(
            "SELECT COUNT(*) FROM approvals WHERE kind='screen_control.lease'"
        ).fetchone()[0]
        assert count == 0
