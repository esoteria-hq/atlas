"""Always allow next time on an expired chat card (`.scratch/card-parity/issues/06-always-allow-
next-time.md`): an Auto Review card that expired in a chat with a rule to save offers it; the
user's click saves the rule to Allow automatically, runs nothing and wakes nobody. A card counts
as expired only while the expiry that dismissed it stands: kept with it, gone once brought back."""

import time
from collections.abc import Callable
from contextlib import closing
from datetime import timedelta
from typing import Any

import pytest

from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.expired_cards import expired_problem
from atlas.store import action_reviews, approvals, card_expiries, db, sessions, tasks
from atlas.store.sessions import Source
from tests.api.rpc import Rpc, RpcError
from tests.fakes.clock import MovableClock
from tests.fakes.fake_hubspot import FakeHubSpot
from tests.fakes.fake_openai import FakeOpenAI
from tests.tools.crm_cards import PILOT
from tests.waits import HANG_GUARD

type Json = dict[str, Any]

TO_CONTRACT = {"record": PILOT, "changes": {"stage": "Contract sent"}}
REASON = "This moves the Acme pilot to Contract sent. Nobody asked for that change."
RULE = "Update deal stages in HubSpot when the user asks"


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"rolodex_check_every": 3600.0, "look_every": 0.01}


def _card_now(rpc: Rpc, card_id: str) -> Json:
    cards = rpc.call("approval.list", {"include_recent": True})["cards"]
    return next(c for c in cards if c["id"] == card_id)


def _until(check: Callable[[], bool]) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(0.05)
    raise AssertionError("never happened")


def _raised(clock: MovableClock, *, source: Source = "chat", rule: str | None = RULE) -> str:
    """An Auto Review card raised in a turn Atlas started itself in a session of `source`, which
    nobody waits on; its id."""
    session = f"unattended-{source}"
    now = clock.now.timestamp()
    with closing(db.connect()) as database:
        sessions.create_session(database, session, source=source, model="m", now=now)
        woke = sessions.add_message(
            database,
            session,
            sessions.Message(
                "user",
                "The user sent the email.",
                display_metadata=sessions.DisplayMetadata(from_atlas=True),
            ),
            now=now,
        )
        turn = tasks.begin(
            database,
            session_id=session,
            message_id=woke,
            instruction="The user sent the email.",
            trigger="chat",
            toolset="chat",
            owner="test",
            now=now,
        )
        tasks.finish(database, turn, "completed", now=now)
        payload: Json = {"tool": "crm_change", "arguments": TO_CONTRACT, "reason": REASON}
        if rule is not None:
            payload["rule"] = rule
        card = approvals.create_card(
            database,
            session_id=session,
            tool_call_id=f"call-{session}",
            connection_id=None,
            account="Atlas",
            kind="auto_review.action",
            payload=payload,
            summary="Move the Acme pilot to Contract sent",
            now=now,
        )
        action_reviews.bind(database, card.id, turn)
    return card.id


def _expired(rpc: Rpc, clock: MovableClock, *, rule: str | None = RULE) -> str:
    """A chat's Auto Review card nobody answered in 30 minutes; its id."""
    card_id = _raised(clock, rule=rule)
    clock.now += timedelta(minutes=31)
    _until(lambda: _card_now(rpc, card_id)["status"] == "dismissed")
    return card_id


def _next_time(rpc: Rpc, card_id: str, by: str = "pressed") -> Json:
    return rpc.call(
        "approval.decide",
        {"approval_id": card_id, "decision": "always_allow_next_time", "by": by},
    )["card"]


def _allow_rules(rpc: Rpc) -> list[tuple[str, str]]:
    return [(r["text"], r["source"]) for r in rpc.call("auto_review.read")["allow_automatically"]]


def test_an_expired_chat_card_with_a_rule_offers_always_allow_next_time(
    rpc: Rpc, clock: MovableClock
) -> None:
    card_id = _expired(rpc, clock)

    assert _card_now(rpc, card_id)["allow_next_time"] == "offered"


def test_always_allow_next_time_saves_the_rule_and_runs_nothing_and_wakes_nobody(
    rpc: Rpc, clock: MovableClock, fake_openai: FakeOpenAI, fake_hubspot: FakeHubSpot
) -> None:
    card_id = _expired(rpc, clock)
    asked = len(fake_openai.requests)

    saved = _next_time(rpc, card_id)

    assert (saved["status"], saved["allow_next_time"]) == ("dismissed", "saved")
    assert _allow_rules(rpc) == [(RULE, "card")]
    time.sleep(0.3)
    assert fake_hubspot.writes == []
    assert len(fake_openai.requests) == asked
    assert _card_now(rpc, card_id)["allow_next_time"] == "saved"


@pytest.mark.parametrize(
    ("by", "error_code"),
    [("spoken", RpcErrorCode.NEEDS_A_CLICK), ("typed", RpcErrorCode.INVALID_PARAMS)],
)
def test_always_allow_next_time_takes_only_a_click(
    by: str, error_code: RpcErrorCode, rpc: Rpc, clock: MovableClock
) -> None:
    card_id = _expired(rpc, clock)

    with pytest.raises(RpcError) as refused:
        _next_time(rpc, card_id, by=by)

    assert refused.value.code == error_code
    assert _allow_rules(rpc) == []


def test_a_card_still_waiting_has_no_always_allow_next_time(rpc: Rpc, clock: MovableClock) -> None:
    card_id = _raised(clock)

    with pytest.raises(RpcError) as refused:
        _next_time(rpc, card_id)

    assert refused.value.code == RpcErrorCode.INVALID_PARAMS
    assert _card_now(rpc, card_id)["status"] == "pending"
    assert _allow_rules(rpc) == []


def test_a_denied_card_has_no_always_allow_next_time(rpc: Rpc, clock: MovableClock) -> None:
    card_id = _raised(clock)
    rpc.call("approval.decide", {"approval_id": card_id, "decision": "dismiss"})

    assert _card_now(rpc, card_id)["allow_next_time"] is None
    with pytest.raises(RpcError):
        _next_time(rpc, card_id)
    assert _allow_rules(rpc) == []


def test_an_expired_card_with_no_rule_has_no_always_allow_next_time(
    rpc: Rpc, clock: MovableClock
) -> None:
    card_id = _expired(rpc, clock, rule=None)

    assert _card_now(rpc, card_id)["allow_next_time"] is None
    with pytest.raises(RpcError):
        _next_time(rpc, card_id)
    assert _allow_rules(rpc) == []


def test_a_card_outside_a_chat_has_no_always_allow_next_time(rpc: Rpc, clock: MovableClock) -> None:
    card_id = _raised(clock, source="job")
    with closing(db.connect()) as database:
        card = approvals.find_card(database, card_id)
        assert card is not None
        # Expired as a chat card is, though only a chat's cards ever expire.
        approvals.dismiss(
            database, card_id, now=clock.now.timestamp(), problem=expired_problem(card)
        )
        card_expiries.record(database, card_id, now=clock.now.timestamp(), waited=1800)

    assert _card_now(rpc, card_id)["allow_next_time"] is None
    with pytest.raises(RpcError):
        _next_time(rpc, card_id)
    assert _allow_rules(rpc) == []


def test_a_chat_card_atlas_withdrew_has_no_always_allow_next_time_though_worded_as_expired(
    rpc: Rpc, clock: MovableClock
) -> None:
    card_id = _raised(clock)
    with closing(db.connect()) as database:
        card = approvals.find_card(database, card_id)
        assert card is not None
        approvals.dismiss(
            database, card_id, now=clock.now.timestamp(), problem=expired_problem(card)
        )

    shown = _card_now(rpc, card_id)
    assert shown["allow_next_time"] is None
    # A card counts as expired as the store kept it, never by its words: this one Atlas withdrew.
    assert shown["outcome"]["state"] == "withdrawn"
    with pytest.raises(RpcError):
        _next_time(rpc, card_id)
    assert _allow_rules(rpc) == []


def test_an_expired_card_brought_back_and_then_denied_has_no_always_allow_next_time(
    rpc: Rpc, clock: MovableClock
) -> None:
    card_id = _expired(rpc, clock)
    # Brought back while its turn's time hadn't run out again, so it waits.
    clock.now -= timedelta(minutes=31)
    rpc.call("trail.bring_back", {"card": "approval", "id": card_id})
    assert _card_now(rpc, card_id)["status"] == "pending"

    rpc.call("approval.decide", {"approval_id": card_id, "decision": "dismiss"})

    shown = _card_now(rpc, card_id)
    assert shown["outcome"]["state"] == "denied"
    assert shown["allow_next_time"] is None
    with pytest.raises(RpcError):
        _next_time(rpc, card_id)
    assert _allow_rules(rpc) == []


def test_a_card_whose_expiry_cant_be_kept_stays_waiting(rpc: Rpc, clock: MovableClock) -> None:
    """Expired and kept as expired land together: never a card dismissed with no reason kept."""
    card_id = _raised(clock)
    with closing(db.connect()) as database:
        database.execute(
            "CREATE TRIGGER expiry_fails BEFORE INSERT ON card_expiries"
            " BEGIN SELECT RAISE(ABORT, 'disk full'); END"
        )

    clock.now += timedelta(minutes=31)
    time.sleep(0.5)

    assert _card_now(rpc, card_id)["status"] == "pending"
