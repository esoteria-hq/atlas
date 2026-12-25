"""A connection Atlas lost access to, or stopped observing, is one Stuck card that needs the
user; the event work lost access held carries on once the user connects it again."""

from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.api import brief_delivery, calendar, stuck_connections
from atlas.connections.reach import Using
from atlas.integrations.providers import Providers
from atlas.store import (
    custom_mcp,
    db,
    sessions,
    stuck_cards,
    tasks,
    unread_sources,
    watched_stuck_cards,
)
from atlas.store.connections import (
    Connection,
    find_connection,
    mark_needs_reconnect,
    save_connection,
)
from tests.api.google_accounts import connect_google
from tests.api.loop_passes import Passes, notifications_of
from tests.api.model_calls import received, wait_calls
from tests.api.rpc import Rpc
from tests.api.test_source_observers import gmail_tells_atlas
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold
from tests.fakes.google_data import Mail
from tests.waits import until


@pytest.fixture
def app_options(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.setattr("atlas.api.stuck_connections.PASS_EVERY", 0.05)
    return {"observe_sources": True}


@pytest.fixture
def passes(monkeypatch: pytest.MonkeyPatch) -> Passes:
    return Passes(monkeypatch, "atlas.api.stuck_connections.sync")


def stuck(rpc: Rpc) -> list[dict[str, Any]]:
    return [c for c in rpc.call("execution.list")["cards"] if c["origin"]["kind"] == "connection"]


def test_lost_access_holds_the_work_on_one_stuck_card_and_connecting_again_resumes_it(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    passes: Passes,
) -> None:
    paths.config_file().write_text("execution:\n  active_tasks: 1\n")
    review = Hold()
    fake_openai.reply(review, "Account review finished quietly.")
    account = connect_google(rpc, browser, fake_google, "rep@acme.com")
    review.wait_reached()
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            "po-thread",
            sender="Customer <buyer@customer.com>",
            subject="Pilot PO",
            text="The pilot PO is attached; please prepare the invoice.",
            received=int(clock().timestamp() * 1000),
        )
    )
    gmail_tells_atlas(account, clock)
    until(lambda: received("mail.changed"))
    fake_google.revoke_sign_in("rep@acme.com")
    review.release()

    [card] = until(lambda: stuck(rpc))
    assert card["title"] == "Google stopped letting Atlas in"
    assert card["needs_you"] is True
    assert "Connect it again" in card["stuck"]["reason"]
    assert (card["stuck"]["fix"], card["stuck"]["connector"]) == ("connect", "google")
    assert card["communication"] is None
    assert card["task"]["wait_reason"] == "connect"
    held = until(
        lambda: [t for t in rpc.call("task.list")["tasks"] if t["wait_reason"] == "lost-access"]
    )
    assert len(held) == 1
    assert len(fake_openai.requests) == 1

    with closing(db.connect()) as database:
        mark_needs_reconnect(
            database, find_connection(database, account), "Google refused the sign-in again."
        )
    passes.wait()
    assert [c["id"] for c in stuck(rpc)] == [card["id"]]
    assert notifications_of(card["id"]) == 1

    fake_openai.reply("Read the pilot PO quietly.")
    connect_google(rpc, browser, fake_google, "rep@acme.com")
    wait_calls(rpc, fake_openai, 2)
    assert "The pilot PO is attached" in str(fake_openai.requests[-1]["input"])
    until(lambda: not stuck(rpc))


def test_a_lost_custom_connection_s_card_calls_it_by_the_name_the_user_gave_it(
    rpc: Rpc, clock: MovableClock
) -> None:
    with closing(db.connect()) as database:
        saved = custom_mcp.save(
            database,
            name="Company CRM",
            url="https://tools.example/mcp",
            auth="oauth",
            tools=[],
            now=clock().timestamp(),
        )
        mark_needs_reconnect(
            database, find_connection(database, saved.id), "Sign in again from Connectors."
        )

    [card] = until(lambda: stuck(rpc))
    assert card["title"] == "Company CRM stopped letting Atlas in"
    assert card["stuck"]["need"] == "Reconnect Company CRM so Atlas can read and act there again."
    assert card["stuck"]["reason"].startswith("Company CRM no longer accepts Atlas's sign-in")
    assert "Custom MCP" not in f"{card['title']} {card['stuck']['need']} {card['stuck']['reason']}"
    assert card["about"]["item"]["app"] == "Company CRM"
    assert (card["stuck"]["fix"], card["stuck"]["connector"]) == ("connect", "custom_mcp")
    with closing(db.connect()) as database:
        told = database.execute(
            "SELECT heading FROM task_notifications WHERE task_id=?", (card["id"],)
        ).fetchall()
    assert told == [("Company CRM stopped letting Atlas in",)]


def test_a_source_that_stays_interrupted_is_stuck_until_it_answers_again(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    passes: Passes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_openai.reply("Account review finished quietly.")
    account = connect_google(rpc, browser, fake_google, "rep@acme.com")
    wait_calls(rpc, fake_openai, 1)
    fake_google.refuse_gmail("rep@acme.com", 500)
    gmail_tells_atlas(account, clock)

    def gmail() -> str:
        return next(h for h in rpc.call("source.list")["connections"] if h["product"] == "Gmail")[
            "state"
        ]

    looks = Passes(monkeypatch, "atlas.api.source_observers.receive_promises")

    def checked(state: str) -> bool:
        clock.now += timedelta(seconds=61)
        looks.wait()
        return gmail() == state

    until(lambda: checked("interrupted"))
    passes.wait()
    assert stuck(rpc) == []

    clock.now += timedelta(minutes=16)
    [card] = until(lambda: stuck(rpc))
    assert card["title"] == "Atlas stopped watching Gmail"
    assert card["needs_you"] is True
    assert "Try again checks it now" in card["stuck"]["reason"]
    assert card["stuck"]["need"] == (
        "Press Try again so Atlas checks Google now; it keeps trying by itself meanwhile."
    )
    assert card["stuck"]["fix"] == "try_again"
    assert "connector" not in card["stuck"]
    assert notifications_of(card["id"]) == 1

    fake_google.heal_gmail("rep@acme.com")
    until(lambda: checked("none"))
    until(lambda: not stuck(rpc))


def test_a_stopped_connection_card_stays_off_while_its_trouble_holds(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    passes: Passes,
) -> None:
    fake_openai.reply("Account review finished quietly.")
    account = connect_google(rpc, browser, fake_google, "rep@acme.com")
    wait_calls(rpc, fake_openai, 1)
    with closing(db.connect()) as database:
        mark_needs_reconnect(
            database, find_connection(database, account), "Google refused the sign-in."
        )
    [card] = until(lambda: stuck(rpc))
    assert rpc.call("task.stop", {"task_id": card["id"]})["accepted"] is True
    passes.wait()
    assert stuck(rpc) == []
    stopped = rpc.call("execution.get", {"task_id": card["id"]})["card"]
    assert (stopped["stuck"], stopped["needs_you"]) == (None, False)
    assert notifications_of(card["id"]) == 1


def test_one_connection_that_cant_be_checked_never_keeps_another_from_its_stuck_card(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_openai.reply("Account review finished quietly.")
    fake_openai.reply("Account review finished quietly.")
    broken = connect_google(rpc, browser, fake_google, "rep@acme.com")
    other = connect_google(rpc, browser, fake_google, "rep@beta.com")
    wait_calls(rpc, fake_openai, 2)
    ensure = stuck_connections.ensure_card

    def breaks_one(agent: Any, database: Any, key: str, **card: Any) -> bool:
        if key.endswith(broken):
            raise RuntimeError("a bug in Atlas")
        return ensure(agent, database, key, **card)

    monkeypatch.setattr(stuck_connections, "ensure_card", breaks_one)
    with closing(db.connect()) as database:
        mark_needs_reconnect(
            database, find_connection(database, broken), "Google refused the sign-in."
        )
        mark_needs_reconnect(
            database, find_connection(database, other), "Google refused the sign-in."
        )
    [card] = until(lambda: stuck(rpc))
    assert card["origin"]["id"] == other


def test_repeat_google_revocation_stuck_card_includes_security_checkup_link(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    from atlas.integrations.sign_out_reasons import GOOGLE_SECURITY_CHECKUP_URL

    fake_openai.reply("Account review finished quietly.")
    account = connect_google(rpc, browser, fake_google, "maya@acme.com")
    wait_calls(rpc, fake_openai, 1)
    with closing(db.connect()) as database:
        mark_needs_reconnect(
            database,
            find_connection(database, account),
            "Google revoked Atlas's sign-in.",
            reason="revoked",
            now=clock().timestamp() + 3600,
        )
    until(lambda: stuck(rpc))
    clock.now += timedelta(hours=2)
    connect_google(rpc, browser, fake_google, "maya@acme.com")
    until(lambda: not stuck(rpc))
    clock.now += timedelta(hours=2)
    with closing(db.connect()) as database:
        mark_needs_reconnect(
            database,
            find_connection(database, account),
            "Google revoked Atlas's sign-in.",
            reason="revoked",
            now=clock().timestamp(),
        )

    [card] = until(lambda: stuck(rpc))
    assert GOOGLE_SECURITY_CHECKUP_URL in card["stuck"]["reason"]
    assert "signed atlas out more than once recently" in card["stuck"]["reason"].lower()


def card_maker(database: db.sqlite3.Connection, now: float) -> Any:
    """An agent that only makes a card's task, as `Agent.run` does for one that runs no model."""

    class FakeAgent:
        def run(self, session_id: str, title: str, **_kwargs: Any) -> None:
            sessions.create_session(database, session_id, source="event", model="", now=now)
            message_id = sessions.add_message(
                database, session_id, sessions.Message("user", title), now=now
            )
            tasks.begin(
                database,
                session_id=session_id,
                message_id=message_id,
                instruction=title,
                trigger="event",
                toolset="proactive",
                owner="atlas",
                now=now,
            )

    return FakeAgent()


def google_account(database: db.sqlite3.Connection, address: str, now: float) -> Connection:
    return save_connection(
        database,
        provider="google",
        address=address,
        name="Maya",
        scopes=("https://www.googleapis.com/auth/calendar",),
        now=now,
    )


def test_the_connection_check_and_the_brief_loop_leave_an_unchanged_card_alone(
    fake_google: FakeGoogle, clock: MovableClock
) -> None:
    now = clock().timestamp()
    with closing(db.connect()) as database:
        agent = card_maker(database, now)
        using = Using(database, Providers(fake_google.provider()), clock)
        accounts = [google_account(database, f"maya{n}@acme.com", now) for n in range(3)]
        for account, reason in zip(accounts, (None, "expired", "revoked"), strict=True):
            mark_needs_reconnect(database, account, "Refused.", reason=reason, now=now)
        unread_sources.began(database, accounts[0].id, "gmail", "Gmail", now=now)

        def both_check(at: float) -> int:
            """The rows a pass of each loop writes: any one of them wakes the other loop."""
            before = database.total_changes
            stuck_connections.sync(agent, database, at)
            selected = calendar.selected(using, None)
            assert selected is not None
            brief_delivery.calendar_stuck(
                agent, database, selected, True, datetime.fromtimestamp(at, UTC)
            )
            return database.total_changes - before

        assert both_check(now) > 0
        assert [both_check(now + 60 * minute) for minute in range(1, 4)] == [0, 0, 0]

        seen = find_connection(database, accounts[0].id)
        mark_needs_reconnect(database, seen, "Refused.", reason="admin_blocked", now=now)
        assert both_check(now + 300) > 0
        card = watched_stuck_cards.open_task(database, f"connection:{accounts[0].id}")
        assert card is not None
        told = stuck_cards.find(database, card)
        assert told is not None and "administrator blocked" in told.reason
        assert both_check(now + 360) == 0


def test_ensure_card_opens_atomically_and_never_creates_a_duplicate_for_the_same_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with closing(db.connect()) as database:
        seen_in_transaction: list[bool] = []
        original_open_task = watched_stuck_cards.open_task

        def check_inside_tx(conn: Any, key: str) -> str | None:
            seen_in_transaction.append(conn.in_transaction)
            return original_open_task(conn, key)

        monkeypatch.setattr(watched_stuck_cards, "open_task", check_inside_tx)
        now = 1_797_600_000.0
        agent = card_maker(database, now)
        stuck_connections.ensure_card(
            agent,
            database,
            "calendar",
            title="Meeting briefs need your calendar",
            text="Connect your calendar.",
            origin_id="calendar",
            fix="connect",
            connector="google",
            now=now,
        )
        assert seen_in_transaction and seen_in_transaction[0] is True

        database.execute("DELETE FROM watched_stuck_cards WHERE key='calendar'")
        stuck_connections.ensure_card(
            agent,
            database,
            "calendar",
            title="Meeting briefs need your calendar",
            text="Connect your calendar again.",
            origin_id="calendar",
            fix="connect",
            connector="google",
            now=now + 1.0,
        )
        rows = database.execute(
            "SELECT task_id FROM execution_cards WHERE origin_kind='connection' AND origin_id=?",
            ("calendar",),
        ).fetchall()
        assert len(rows) == 1
