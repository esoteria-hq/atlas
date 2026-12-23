"""Foreground full-desktop tools (`screen_control`), self-click barrier, observation freshness,
Action Floor hold with lease pause/resume, Allow-once non-carryover, and user abort handling."""

import json
import sqlite3
from collections.abc import Awaitable, Callable, Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from atlas.api.approval_cards import ApprovalDesk
from atlas.api.card_publications import CardPublications
from atlas.api.contracts.screen_control import DeviceScreenAborted
from atlas.devices.devices import Devices
from atlas.memory.store import MemoryStore
from atlas.pictures import Picture
from atlas.store import approvals, sessions, tasks
from atlas.store.db import connect
from atlas.tools import declarations, screen_lease
from atlas.tools.action_decision import before_a_call, levels
from atlas.tools.action_decision.decision import Refused, RunsNow, WaitsOnCard
from atlas.tools.declarations import OnTheMac
from atlas.tools.registry import subagent_manifest
from atlas.tools.tool_context import (
    ActionContext,
    DecisionContext,
    RunContext,
    ServiceContext,
    ToolContext,
)
from atlas.tools.toolsets import DRIVES_THE_USERS_SCREEN, USERS_SCREEN_CONTROL
from tests.api.fake_mac import FakeMac, mac_on_the_line
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.scripted_reviewer import ScriptedReviewer, allow
from tests.waits import until


@pytest.fixture
def live_handles(monkeypatch: pytest.MonkeyPatch) -> Generator[dict[str, Any], None, None]:
    captured: dict[str, Any] = {}
    original_init = ApprovalDesk.__init__

    def spy_init(self: ApprovalDesk, *args: Any, **kwargs: Any) -> None:
        original_init(self, *args, **kwargs)
        captured["desk"] = self
        captured["publications"] = args[1]
        captured["devices"] = args[2]

    monkeypatch.setattr(ApprovalDesk, "__init__", spy_init)
    yield captured


@pytest.fixture(autouse=True)
def _install_level_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    async def allow_all(_name: str, _parsed: dict[str, Any], context: ToolContext) -> ToolContext:
        return context

    monkeypatch.setattr(levels, "_gate", allow_all)


def _make_task(db: sqlite3.Connection, session_id: str) -> tasks.Task:
    if db.execute("SELECT 1 FROM sessions WHERE id=?", (session_id,)).fetchone() is None:
        sessions.create_session(db, session_id, source="chat", model="gpt-6-luna", now=100.0)
    msg = sessions.add_message(
        db, session_id, sessions.Message(role="user", content="Click Next on my screen"), now=100.0
    )
    return tasks.begin(
        db,
        session_id=session_id,
        message_id=msg,
        instruction="Click Next on my screen",
        trigger="chat",
        toolset="chat",
        owner="test",
        now=100.0,
    )


def _context(
    db: sqlite3.Connection,
    task: tasks.Task,
    devices: Devices,
    clock: MovableClock,
    *,
    permission_level: Any = "auto_review",
    look_at: Any = None,
    auto_review: Any = None,
) -> ToolContext:
    async def default_look(picture: Picture, question: str, *, rep_file: bool = False) -> str:
        _ = rep_file
        assert picture.data == "UkFXLVBJWEVMUw=="
        assert "1440×900" in question
        return "Next button at (420, 260); Send button at (700, 500)."

    return ToolContext(
        session_id=task.session_id,
        memory=MemoryStore(clock=clock),
        database=db,
        clock=clock,
        services=ServiceContext(devices=devices, look_at=look_at or default_look),
        run_state=RunContext(trigger="chat", tool_call_id="call-screen-1", task=task),
        decision=DecisionContext(auto_review=auto_review or ScriptedReviewer(otherwise=allow())),
        action=ActionContext(permission_level=permission_level),
    )


def _run_on_portal[T](
    mac: FakeMac,
    coro_fn: Callable[[], Awaitable[T]],
    respond: Callable[[], None] | None = None,
) -> T:
    if respond is None:
        return mac.socket.portal.call(coro_fn)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(mac.socket.portal.call, coro_fn)
        respond()
        return future.result()


def _grant_lease(
    rpc: Rpc, mac: FakeMac, devices: Devices, session_id: str, clock: MovableClock
) -> tuple[tasks.Task, str]:
    with closing(connect()) as db:
        chat_task = _make_task(db, session_id)

        async def ask_lease() -> Any:
            return await before_a_call.decide_call(
                "LookAtComputerScreen", {}, _context(db, chat_task, devices, clock)
            )

        decision = _run_on_portal(mac, ask_lease)
        assert isinstance(decision, WaitsOnCard)
        assert decision.card_id is not None
        card_id = decision.card_id
    rpc.call("approval.decide", {"approval_id": card_id, "decision": "approve"})
    ask = mac.next_ask()
    assert ask["method"] == "screen.lease_start"
    lease_id = str(ask["params"]["lease_id"])
    mac.answer(
        ask, {"lease_id": lease_id, "active": True, "suspended": False, "expires_at": 9999.0}
    )
    until(lambda: devices.screen_leases.active_for_task(chat_task.id) is not None)
    return chat_task, lease_id


def _look_at_screen(
    mac: FakeMac,
    chat_task: tasks.Task,
    devices: Devices,
    clock: MovableClock,
    observation_id: str = "obs-1",
) -> dict[str, Any]:
    async def run_look() -> str:
        with closing(connect()) as db:
            ctx = _context(db, chat_task, devices, clock)
            decision = await before_a_call.decide_call("LookAtComputerScreen", {}, ctx)
            assert isinstance(decision, RunsNow)
            tool = declarations.declaration("LookAtComputerScreen")
            assert tool is not None
            return await cast(
                Awaitable[str],
                tool.handler({"question": "Where is the Next button?"}, decision.context),
            )

    def answer_screenshot() -> None:
        ask = mac.next_ask()
        assert ask["method"] == "screen.screenshot"
        mac.answer(
            ask,
            {
                "observation_id": observation_id,
                "image": {"media_type": "image/jpeg", "data": "UkFXLVBJWEVMUw=="},
                "width": 1400,
                "height": 875,
                "screen_bounds": {"x": 0, "y": 0, "width": 1440, "height": 900},
                "scale": 1400 / 1440,
                "excluded_rects": [{"x": 0, "y": 0, "width": 320, "height": 200}],
            },
        )

    return json.loads(_run_on_portal(mac, run_look, answer_screenshot))


def test_foreground_screen_tools_are_offered_only_to_user_computer_use_when_enabled() -> None:
    assert subagent_manifest("userComputerUse").gives >= DRIVES_THE_USERS_SCREEN
    assert not (DRIVES_THE_USERS_SCREEN & subagent_manifest("executor").gives)
    assert not (DRIVES_THE_USERS_SCREEN & subagent_manifest("computerUse").gives)
    for name in DRIVES_THE_USERS_SCREEN:
        needs = declarations.needs_of(name)
        assert isinstance(needs, OnTheMac)
        assert needs.connector == USERS_SCREEN_CONTROL


def test_look_at_screen_keeps_pixels_out_of_history_and_enforces_observation_freshness(
    live_handles: dict[str, Any], client: TestClient, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    devices: Devices = live_handles["devices"]

    with mac_on_the_line(client, USERS_SCREEN_CONTROL, device_id="mac-fg-1") as mac:
        chat_task, _lease_id = _grant_lease(rpc, mac, devices, session, clock)

        async def click_with(obs_id: str) -> Any:
            with closing(connect()) as db:
                return await before_a_call.decide_call(
                    "ClickComputerScreen",
                    {"observation_id": obs_id, "x": 420, "y": 260},
                    _context(db, chat_task, devices, clock),
                )

        stale = _run_on_portal(mac, lambda: click_with("missing"))
        assert isinstance(stale, Refused)
        assert stale.category == "stale_observation"

        looked = _look_at_screen(mac, chat_task, devices, clock, observation_id="obs-1")
        assert looked["observation_id"] == "obs-1"
        assert "Next button" in looked["description"]
        assert "UkFXLVBJWEVMUw==" not in json.dumps(looked)

        # A newer observation supersedes the old one.
        looked_2 = _look_at_screen(mac, chat_task, devices, clock, observation_id="obs-2")
        assert looked_2["observation_id"] == "obs-2"
        old_refused = _run_on_portal(mac, lambda: click_with("obs-1"))
        assert isinstance(old_refused, Refused)
        assert old_refused.category == "stale_observation"


def test_atlas_window_blocked_refuses_immediately_without_raising_a_card(
    live_handles: dict[str, Any], client: TestClient, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    devices: Devices = live_handles["devices"]

    with mac_on_the_line(client, USERS_SCREEN_CONTROL, device_id="mac-fg-2") as mac:
        chat_task, _lease_id = _grant_lease(rpc, mac, devices, session, clock)
        _look_at_screen(mac, chat_task, devices, clock, observation_id="obs-1")

        async def decide_click() -> Any:
            with closing(connect()) as db:
                return await before_a_call.decide_call(
                    "ClickComputerScreen",
                    {"observation_id": "obs-1", "x": 350, "y": 50},
                    _context(db, chat_task, devices, clock),
                )

        # Atlas moved over this initially visible point after the screenshot.
        def refuse_hit_test() -> None:
            ask = mac.next_ask()
            assert ask["method"] == "screen.hit_test"
            mac.refuse(ask, "atlas_window_blocked", "That point is inside an Atlas window.")

        decision = _run_on_portal(mac, decide_click, refuse_hit_test)
        assert isinstance(decision, Refused)
        assert json.loads(decision.output)["code"] == "atlas_window_blocked"


def test_floor_hold_suspends_lease_and_allow_once_never_carries_over(
    live_handles: dict[str, Any], client: TestClient, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    devices: Devices = live_handles["devices"]
    publications: CardPublications = live_handles["publications"]

    with mac_on_the_line(client, USERS_SCREEN_CONTROL, device_id="mac-fg-3") as mac:
        chat_task, lease_id = _grant_lease(rpc, mac, devices, session, clock)
        _look_at_screen(mac, chat_task, devices, clock, observation_id="obs-1")

        args = {"observation_id": "obs-1", "x": 700, "y": 500}

        async def decide_click(click_args: dict[str, Any], level: str) -> Any:
            with closing(connect()) as db:
                return await before_a_call.decide_call(
                    "ClickComputerScreen",
                    click_args,
                    _context(db, chat_task, devices, clock, permission_level=level),
                )

        def answer_send_hit() -> None:
            ask = mac.next_ask()
            assert ask["method"] == "screen.hit_test"
            mac.answer(ask, {"app": "Mail", "pid": 512, "ax_role": "AXButton", "title": "Send"})

        held = _run_on_portal(mac, lambda: decide_click(args, "always_allow"), answer_send_hit)
        assert isinstance(held, WaitsOnCard)
        assert held.card_id is not None

        mac.socket.portal.call(publications.request, held.card_id)
        suspend_ask = mac.next_ask()
        assert suspend_ask["method"] == "screen.lease_suspend"
        assert suspend_ask["params"]["lease_id"] == lease_id
        mac.answer(
            suspend_ask,
            {"lease_id": lease_id, "active": True, "suspended": True, "expires_at": 9999.0},
        )

        rpc.call("approval.decide", {"approval_id": held.card_id, "decision": "approve"})
        resume_ask = mac.next_ask()
        assert resume_ask["method"] == "screen.lease_resume"
        mac.answer(
            resume_ask,
            {"lease_id": lease_id, "active": True, "suspended": False, "expires_at": 9999.0},
        )
        click_ask = mac.next_ask()
        assert click_ask["method"] == "screen.click"
        assert click_ask["params"]["lease_id"] == lease_id
        assert click_ask["params"]["observation_id"] == "obs-1"
        mac.answer(click_ask, {"via": "events"})

        card_id = held.card_id

        def card_settled() -> bool:
            with closing(connect()) as db:
                card = approvals.find_card(db, card_id)
                return card is not None and card.status == "sent"

        until(card_settled)

        # A subsequent screen click does NOT inherit Allow once from the earlier screen action.
        second_args = {"observation_id": "obs-1", "x": 710, "y": 510}
        second = _run_on_portal(
            mac, lambda: decide_click(second_args, "auto_review"), answer_send_hit
        )
        assert isinstance(second, WaitsOnCard)


def test_user_aborted_stops_foreground_screen_actions_immediately(
    live_handles: dict[str, Any], client: TestClient, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    devices: Devices = live_handles["devices"]

    with mac_on_the_line(client, USERS_SCREEN_CONTROL, device_id="mac-fg-4") as mac:
        chat_task, lease_id = _grant_lease(rpc, mac, devices, session, clock)
        _look_at_screen(mac, chat_task, devices, clock, observation_id="obs-1")

        mac.socket.send_json(
            DeviceScreenAborted(
                type="screen.aborted", lease_id=lease_id, reason="physical_input"
            ).model_dump()
        )
        until(lambda: devices.screen_leases.aborted_reason(chat_task.id) == "physical_input")

        async def decide_after_abort() -> Any:
            with closing(connect()) as db:
                return await before_a_call.decide_call(
                    "ClickComputerScreen",
                    {"observation_id": "obs-1", "x": 420, "y": 260},
                    _context(db, chat_task, devices, clock),
                )

        refused = _run_on_portal(mac, decide_after_abort)
        assert isinstance(refused, Refused)
        assert "stopped" in refused.output
        with closing(connect()) as db:
            assert screen_lease.active_lease(_context(db, chat_task, devices, clock)) is None


def test_unlabeled_click_in_known_app_routes_through_auto_review_with_target_and_strips_step(
    live_handles: dict[str, Any], client: TestClient, rpc: Rpc, clock: MovableClock
) -> None:
    from atlas.tools.tool_context import ReviewAnswer, ReviewedCall

    session = rpc.call("session.create")["session_id"]
    devices: Devices = live_handles["devices"]
    seen_calls: list[ReviewedCall] = []

    async def allow_review(call: ReviewedCall, _context: ToolContext) -> ReviewAnswer:
        seen_calls.append(call)
        return ReviewAnswer(
            blocked=False,
            failed=False,
            reason="Ordinary click inside Spotify.",
            proposed_allow_rule=None,
            verdict={"decision": "ALLOW"},
            review_id="rev-1",
            run_id=None,
        )

    with mac_on_the_line(client, USERS_SCREEN_CONTROL, device_id="mac-fg-5") as mac:
        chat_task, lease_id = _grant_lease(rpc, mac, devices, session, clock)
        _look_at_screen(mac, chat_task, devices, clock, observation_id="obs-1")

        args = {
            "observation_id": "obs-1",
            "x": 386,
            "y": 60,
            "step": "Focus Spotify to play English playlist",
        }

        async def decide_and_run() -> dict[str, Any]:
            with closing(connect()) as db:
                ctx = _context(
                    db,
                    chat_task,
                    devices,
                    clock,
                    permission_level="auto_review",
                    auto_review=allow_review,
                )
                decision = await before_a_call.decide_call("ClickComputerScreen", args, ctx)
                assert isinstance(decision, RunsNow)
                tool = declarations.declaration("ClickComputerScreen")
                assert tool is not None
                out = await cast(Awaitable[str], tool.handler(args, decision.context))
                return json.loads(out)

        def answer_spotify_hit_and_click() -> None:
            hit_ask = mac.next_ask()
            assert hit_ask["method"] == "screen.hit_test"
            mac.answer(
                hit_ask,
                {
                    "app": "Spotify",
                    "pid": 57499,
                    "bundle_id": "com.spotify.client",
                    "ax_role": "AXGroup",
                    "title": "",
                    "description": "",
                },
            )
            click_ask = mac.next_ask()
            assert click_ask["method"] == "screen.click"
            assert click_ask["params"]["lease_id"] == lease_id
            assert "step" not in click_ask["params"]
            mac.answer(click_ask, {"via": "events"})

        result = _run_on_portal(mac, decide_and_run, answer_spotify_hit_and_click)
        assert result["via"] == "events"
        assert len(seen_calls) == 1
        assert seen_calls[0].arguments["step"] == "Focus Spotify to play English playlist"
        assert seen_calls[0].arguments["target"]["app"] == "Spotify"
