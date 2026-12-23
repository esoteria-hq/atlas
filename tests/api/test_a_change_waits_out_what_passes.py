"""A change Atlas is still deciding on when its account can't be used keeps waiting when that passes
(the account needs reconnecting, proactivity or the app is switched off), and starts its one
Wake-up once it has; it is dropped only when nothing brings it back (the account was removed, its
permissions changed)."""

from collections.abc import Callable
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.store import connections, db, observations
from tests.api.google_accounts import connect_google
from tests.api.model_calls import wait_calls
from tests.api.rpc import Rpc
from tests.api.test_forget_everything_stops_background_loops import HeldDecisions
from tests.api.test_source_observers import gmail_tells_atlas
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold
from tests.fakes.google_data import Mail
from tests.waits import quiet_for, until

ME = "sam@acme.com"
SUBJECT = "Order form for the pilot"


@pytest.fixture
def decision_model() -> HeldDecisions:
    return HeldDecisions(yes={"buyer": 0.9})


@pytest.fixture
def app_options(decision_model: HeldDecisions) -> dict[str, Any]:
    return {"observe_sources": True, "decider": decision_model}


def _signed_out(account: str) -> None:
    with closing(db.connect()) as database:
        seen = connections.find_connection(database, account)
        assert connections.mark_needs_reconnect(database, seen, "Google signed it out.")


def _removed(account: str) -> None:
    with closing(db.connect()) as database:
        connections.delete_connection(database, account)


def _fewer_permissions(account: str) -> None:
    with closing(db.connect()) as database:
        connections.save_settings(database, account, {"calendar": "off"})


def _proactivity_off(_account: str) -> None:
    paths.config_file().write_text("proactivity:\n  enabled: false\n")


def _kept(item: str) -> observations.KeptMail:
    with closing(db.connect()) as database:
        [kept] = observations.kept(database, item=item)
        return kept


def _settled(item: str) -> observations.KeptMail:
    """The change once Atlas stopped deciding on it."""

    def ended() -> observations.KeptMail | None:
        kept = _kept(item)
        return kept if kept.waiting_reason or kept.closed_reason or kept.task_id else None

    return until(ended)


def _wake_ups() -> int:
    with closing(db.connect()) as database:
        [count] = database.execute(
            "SELECT COUNT(*) FROM tasks WHERE toolset='wake_up' AND parent_id IS NULL"
        ).fetchone()
        return count


@pytest.fixture
def deciding(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: HeldDecisions,
) -> tuple[str, Hold]:
    """The Gmail account, and the hold the decision on its one new email waits at."""
    fake_openai.reply("Connected account reviewed privately; no useful result.")
    account = connect_google(rpc, browser, fake_google, ME)
    wait_calls(rpc, fake_openai, 1)
    fake_openai.fallback_reply("Nothing that needs the user.", when=lambda _body: True)
    hold = Hold()
    decision_model.hold = hold
    fake_google.mailbox(ME).add(
        Mail(
            "order-form",
            sender="Dana Reyes <dana@northwind.io>",
            subject=SUBJECT,
            text="Can you send the signed order form by Friday?",
            received=int(clock().timestamp() * 1000),
        )
    )
    gmail_tells_atlas(account, clock)
    hold.wait_reached()
    return account, hold


def _email_id() -> str:
    with closing(db.connect()) as database:
        [kept] = observations.kept_mail(database, subject=SUBJECT)
        return kept.resource


@pytest.mark.parametrize(
    ("stops", "words"),
    [
        (_signed_out, "the connection needs reconnecting; waiting until it is"),
        (_proactivity_off, "proactivity is off"),
    ],
    ids=["needs-reconnecting", "proactivity-off"],
)
def test_an_email_being_decided_on_waits_and_starts_one_wake_up_once_atlas_can_go_on(
    deciding: tuple[str, Hold],
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    clock: MovableClock,
    decision_model: HeldDecisions,
    stops: Callable[[str], None],
    words: str,
) -> None:
    account, hold = deciding
    before, asked = _wake_ups(), len(decision_model.states)
    email = _email_id()

    stops(account)
    hold.release()

    kept = _settled(email)
    assert (kept.waiting_reason, kept.closed_reason, kept.task_id) == (words, None, None)
    since = kept.waiting_since
    assert quiet_for(0.5, lambda: _kept(email).waiting_since != since or _wake_ups() != before)

    paths.config_file().write_text("proactivity:\n  enabled: true\n")
    assert connect_google(rpc, browser, fake_google, ME) == account
    until(lambda: _kept(email).task_id)
    gmail_tells_atlas(account, clock)
    assert quiet_for(1.0, lambda: _wake_ups() != before + 1)
    assert len(decision_model.states) == asked + 1


@pytest.mark.parametrize(
    ("stops", "words"),
    [
        (_removed, "the connection was removed"),
        (_fewer_permissions, "the connection's permissions changed"),
    ],
    ids=["removed", "permissions-changed"],
)
def test_an_email_being_decided_on_is_dropped_when_nothing_brings_its_account_back(
    deciding: tuple[str, Hold], stops: Callable[[str], None], words: str
) -> None:
    account, hold = deciding
    before, email = _wake_ups(), _email_id()

    stops(account)
    hold.release()

    kept = _settled(email)
    assert (kept.closed_reason, kept.waiting_reason, kept.task_id) == (words, None, None)
    assert quiet_for(0.5, lambda: _wake_ups() != before)


def test_a_change_being_decided_on_waits_while_its_app_is_switched_off(
    rpc: Rpc, clock: MovableClock, decision_model: HeldDecisions, fake_openai: FakeOpenAI
) -> None:
    fake_openai.fallback_reply("Nothing that needs the user.", when=lambda _body: True)
    hold = Hold()
    decision_model.hold = hold
    now = clock().timestamp()
    paths.config_file().write_text("finance:\n  providers:\n    stripe: true\n")
    with closing(db.connect()) as database:
        account = connections.save_connection(
            database, provider="stripe", address="acct_1", name="Acme", scopes=(), now=now
        )
        observations.receive(
            database,
            observations.Observation(
                "business.changed",
                account.id,
                "invoice:in_1",
                "v1",
                now,
                {"account_grants": observations.grants_of(account)},
            ),
            now,
        )
    hold.wait_reached()

    paths.config_file().write_text("finance:\n  providers:\n    stripe: false\n")
    hold.release()

    kept = _settled("invoice:in_1")
    assert (kept.waiting_reason, kept.closed_reason) == ("the app is switched off", None)
    paths.config_file().write_text("finance:\n  providers:\n    stripe: true\n")
    until(lambda: _kept("invoice:in_1").task_id)
