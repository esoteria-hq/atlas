"""A message whose sender Atlas couldn't read is kept for the routine that filters by sender until
it can be read: never handed over unchecked, never given to ambient work while a later read could
still say who it is from, and handled once whichever takes it."""

from collections.abc import Callable
from contextlib import closing
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config, paths
from atlas.api import routine_filters
from atlas.store import connections, db, event_ownership, observations
from tests.api.event_routine_cases import warm
from tests.api.google_accounts import connect_microsoft
from tests.api.model_calls import wait_calls
from tests.api.routine_filter_cases import INSTRUCTION, slack_routine
from tests.api.routine_filter_cases import app_options as app_options
from tests.api.rpc import Rpc
from tests.api.test_a_change_waits_out_what_passes import (
    fewer_permissions,
    proactivity_off,
    removed,
    signed_out,
)
from tests.api.test_graph_events import ROUTE, SECRET
from tests.api.test_graph_mail_catchup import bind, mail_health
from tests.api.test_slack_events import ROOT, deliver, payload
from tests.fakes.clock import MovableClock
from tests.fakes.fake_microsoft import FakeMicrosoft, OutlookMail
from tests.fakes.fake_openai import FakeOpenAI, Hold
from tests.fakes.fake_slack import FakeSlack
from tests.waits import quiet_for, until

ME = "user@contoso.com"
EMAIL = "buyer-po"
FROM_BUYER = {"sent_by": ["buyer@contoso.com"]}
FROM_SOMEONE_ELSE = {"sent_by": ["someone@contoso.com"]}
SIGNED_OUT = "the connection needs reconnecting; waiting until it is"
OFF = "proactivity is off"
APP_OFF = "the app is switched off"
UNREAD = "Atlas couldn't read who it is from; it will try again"
THREAD = "C0DEAL:" + ROOT
ALWAYS = 1000


@pytest.fixture
def outlook(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> str:
    """The Outlook account Atlas watches, holding one new email from buyer@contoso.com."""
    fake_openai.reply("Connection assessed quietly.")
    account = connect_microsoft(rpc, browser, fake_microsoft, ME)
    wait_calls(rpc, fake_openai, 1)
    bind(account)
    until(lambda: mail_health(rpc)["state"] == "monitoring")
    fake_openai.fallback_reply("Looked at the email quietly.", when=lambda _body: True)
    fake_microsoft.mailbox(ME).add(
        OutlookMail(
            EMAIL,
            "po-thread",
            "buyer@contoso.com",
            "Signed PO",
            text="The buyer replied with the signed PO.",
            received=clock().isoformat(),
        )
    )
    return account


def _outlook_routine(rpc: Rpc, account: str, filters: dict[str, list[str]]) -> str:
    trigger = {"kind": "event", "source": "graph.mail", "connection_id": account, **filters}
    return rpc.call(
        "routine.save",
        {"name": "Buyer replies", "instruction": INSTRUCTION, "trigger": trigger},
    )["routine"]["id"]


def _outlook_tells_atlas(browser: TestClient) -> None:
    notice = {
        "subscriptionId": "sub-mail",
        "clientState": SECRET,
        "tenantId": "tenant-one",
        "changeType": "created",
        "resource": "me/messages/" + EMAIL,
        "resourceData": {"id": EMAIL, "@odata.etag": "v1"},
    }
    assert browser.post("/events/graph/" + ROUTE, json={"value": [notice]}).status_code == 202


def _kept(item: str) -> observations.KeptMail:
    with closing(db.connect()) as database:
        return observations.kept(database, item=item)[0]


def _waits(item: str) -> str:
    """What the message waits for once Atlas stopped looking at it; fails if it was let go of."""

    def ended() -> observations.KeptMail | None:
        kept = _kept(item)
        return kept if kept.waiting_reason or kept.closed_reason or kept.task_id else None

    kept = until(ended)
    assert (kept.closed_reason, kept.task_id) == (None, None)
    return kept.waiting_reason


def _work() -> set[str]:
    """The routine runs and Wake-ups so far, never the card a lost connection gets."""
    with closing(db.connect()) as database:
        rows = database.execute(
            "SELECT id FROM tasks WHERE parent_id IS NULL AND (toolset='wake_up' OR id IN "
            "(SELECT task_id FROM routine_runs))"
        ).fetchall()
        return {row[0] for row in rows}


def _runs(rpc: Rpc, routine: str) -> int:
    return len(next(r for r in rpc.call("routine.list")["routines"] if r["id"] == routine)["runs"])


def _handled_once(rpc: Rpc, routine: str, item: str, before: set[str], *, by_routine: bool) -> None:
    """The message started one piece of work, the routine's or ambient, and nothing more."""
    until(lambda: _kept(item).task_id)
    assert quiet_for(1.0, lambda: len(_work() - before) != 1)
    assert _runs(rpc, routine) == int(by_routine)


@pytest.mark.parametrize(
    ("filters", "by_routine"), [(FROM_BUYER, True), (FROM_SOMEONE_ELSE, False)]
)
def test_an_email_whose_account_signs_out_as_its_sender_is_read_waits_for_the_reconnect(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    outlook: str,
    filters: dict[str, list[str]],
    by_routine: bool,
) -> None:
    routine, before = _outlook_routine(rpc, outlook, filters), _work()
    fake_microsoft.throttle(ALWAYS, status=401, only=EMAIL)

    _outlook_tells_atlas(browser)

    assert _waits("me/messages/" + EMAIL) == SIGNED_OUT
    with closing(db.connect()) as database:
        account = connections.find_connection(database, outlook)
        assert account is not None and account.state == "needs_reconnect"
    assert quiet_for(0.5, lambda: _work() != before)

    fake_microsoft.throttle(0)
    assert connect_microsoft(rpc, browser, fake_microsoft, ME) == outlook
    _handled_once(rpc, routine, "me/messages/" + EMAIL, before, by_routine=by_routine)


@pytest.mark.parametrize(
    ("filters", "by_routine"), [(FROM_BUYER, True), (FROM_SOMEONE_ELSE, False)]
)
def test_an_email_whose_sender_couldnt_be_read_is_read_again_a_minute_later(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    clock: MovableClock,
    outlook: str,
    filters: dict[str, list[str]],
    by_routine: bool,
) -> None:
    routine, before = _outlook_routine(rpc, outlook, filters), _work()
    fake_microsoft.throttle(ALWAYS, status=500, only=EMAIL)

    _outlook_tells_atlas(browser)

    assert _waits("me/messages/" + EMAIL) == UNREAD
    fake_microsoft.throttle(0)
    assert quiet_for(1.0, lambda: _work() != before)

    clock.now += timedelta(seconds=61)
    _handled_once(rpc, routine, "me/messages/" + EMAIL, before, by_routine=by_routine)


def test_an_email_whose_sender_cant_be_read_for_an_hour_goes_to_ambient_work_once(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    clock: MovableClock,
    outlook: str,
) -> None:
    routine, before = _outlook_routine(rpc, outlook, FROM_BUYER), _work()
    fake_microsoft.throttle(ALWAYS, status=500, only=EMAIL)

    _outlook_tells_atlas(browser)
    assert _waits("me/messages/" + EMAIL) == UNREAD
    clock.now += timedelta(minutes=30)
    assert quiet_for(1.0, lambda: _work() != before)

    clock.now += timedelta(minutes=31)
    _handled_once(rpc, routine, "me/messages/" + EMAIL, before, by_routine=False)


def _atlas_can_go_on(
    rpc: Rpc, browser: TestClient, microsoft: FakeMicrosoft, clock: MovableClock
) -> None:
    paths.config_file().write_text("proactivity:\n  enabled: true\n")
    connect_microsoft(rpc, browser, microsoft, ME)
    clock.now += timedelta(seconds=1)


def _app_off(_account: str) -> None:
    paths.config_file().write_text("finance:\n  providers:\n    microsoft: false\n")


@pytest.fixture
def reading(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    outlook: str,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[str, set[str], Hold]:
    """The routine, the work so far, and the hold the check waits at as it reads who the email is
    from, a read that then fails. Outlook is given a switch here, which only finance apps have."""
    monkeypatch.setitem(config.FINANCE_SWITCHES, "microsoft", True)
    routine, before = _outlook_routine(rpc, outlook, FROM_BUYER), _work()
    fake_microsoft.throttle(ALWAYS, status=500, only=EMAIL)
    hold = Hold()
    read = routine_filters._read  # pyright: ignore[reportPrivateUsage] - holds the check's own read

    async def held(*args: Any) -> Any:
        await hold.reach()
        return await read(*args)

    monkeypatch.setattr(routine_filters, "_read", held)
    _outlook_tells_atlas(browser)
    hold.wait_reached()
    return routine, before, hold


@pytest.mark.parametrize(
    ("stops", "words"),
    [(proactivity_off, OFF), (_app_off, APP_OFF)],
    ids=["proactivity-off", "app-off"],
)
def test_an_email_whose_sender_is_being_read_as_atlas_is_switched_off_waits_for_it(
    reading: tuple[str, set[str], Hold],
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    clock: MovableClock,
    outlook: str,
    stops: Callable[[str], None],
    words: str,
) -> None:
    routine, before, hold = reading
    item = "me/messages/" + EMAIL
    stops(outlook)
    hold.release()

    assert _waits(item) == words
    clock.now += timedelta(hours=3)
    assert quiet_for(0.5, lambda: _work() != before)

    _atlas_can_go_on(rpc, browser, fake_microsoft, clock)
    until(lambda: _waits(item) == UNREAD)
    fake_microsoft.throttle(0)
    clock.now += timedelta(seconds=61)
    _handled_once(rpc, routine, item, before, by_routine=True)


@pytest.mark.parametrize(
    ("stops", "words"),
    [
        (removed, "the connection was removed"),
        (fewer_permissions, "the connection's permissions changed"),
    ],
    ids=["removed", "permissions-changed"],
)
def test_an_email_whose_sender_is_being_read_is_dropped_when_nothing_brings_its_account_back(
    reading: tuple[str, set[str], Hold],
    outlook: str,
    stops: Callable[[str], None],
    words: str,
) -> None:
    _routine, before, hold = reading
    stops(outlook)
    hold.release()

    until(lambda: _kept("me/messages/" + EMAIL).closed_reason == words)
    assert quiet_for(0.5, lambda: _work() != before)


@pytest.mark.parametrize(
    ("stops", "words"),
    [(signed_out, SIGNED_OUT), (proactivity_off, OFF)],
    ids=["needs-reconnecting", "proactivity-off"],
)
def test_the_time_atlas_cant_use_the_account_never_counts_towards_the_hour(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    clock: MovableClock,
    outlook: str,
    stops: Callable[[str], None],
    words: str,
) -> None:
    item = "me/messages/" + EMAIL
    routine, before = _outlook_routine(rpc, outlook, FROM_BUYER), _work()
    fake_microsoft.throttle(ALWAYS, status=500, only=EMAIL)
    _outlook_tells_atlas(browser)
    assert _waits(item) == UNREAD

    stops(outlook)
    clock.now += timedelta(hours=3)
    until(lambda: _waits(item) == words)
    _atlas_can_go_on(rpc, browser, fake_microsoft, clock)
    until(lambda: _waits(item) == UNREAD)
    assert quiet_for(0.5, lambda: _work() != before)

    fake_microsoft.throttle(0)
    clock.now += timedelta(seconds=61)
    _handled_once(rpc, routine, item, before, by_routine=True)


def test_an_email_gone_before_its_sender_was_read_isnt_held(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    outlook: str,
) -> None:
    routine, before = _outlook_routine(rpc, outlook, FROM_BUYER), _work()
    fake_microsoft.throttle(ALWAYS, status=404, only=EMAIL)

    _outlook_tells_atlas(browser)

    _handled_once(rpc, routine, "me/messages/" + EMAIL, before, by_routine=False)


def test_a_slack_message_whose_author_couldnt_be_read_waits_for_every_routine_watching_it(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = warm(rpc, browser, fake_slack, fake_openai, clock)
    by_sender = slack_routine(rpc, account, sent_by=["kofi@acme.com"])["id"]
    by_topic = slack_routine(rpc, account, about="Replies about the field visit dates")["id"]
    before = _work()
    clock.now += timedelta(minutes=1)
    fake_openai.fallback_reply("Looked at the change quietly.", when=lambda _body: True)
    fake_slack.fail("users.info", "internal_error")

    assert deliver(browser, clock, payload("Unread")).status_code == 202

    assert _waits(THREAD) == UNREAD
    with closing(db.connect()) as database:
        owners = event_ownership.awaiting_filters(database, _kept(THREAD).id)
        assert {owner.routine_id for owner in owners} == {by_sender, by_topic}
    assert quiet_for(0.5, lambda: _work() != before)

    fake_slack.answer_again("users.info")
    clock.now += timedelta(seconds=61)
    until(lambda: _work() != before)
    assert quiet_for(1.0, lambda: len(_work() - before) != 1)
    assert (_runs(rpc, by_sender), _runs(rpc, by_topic)) == (0, 1)
