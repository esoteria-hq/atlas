"""How fast the envelope reader reads mail back when nothing else happens in the engine, and that
it goes quiet when there is nothing to read."""

from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.api import rolodex_envelopes
from atlas.store.db import connect
from tests.api.google_accounts import connect_google, connect_microsoft
from tests.api.loop_passes import Passes
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.google_data import Mail
from tests.waits import quiet_for, until

NOW = datetime(2026, 10, 9, 3, 0, tzinfo=UTC)
INBOX = "/me/mailFolders/inbox/messages"


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(NOW)


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"rolodex_envelopes"}}


@pytest.fixture
def passes(monkeypatch: pytest.MonkeyPatch) -> Passes:
    """The reader's passes at their real pace, over ten weeks of mail: ten pages of Outlook, which
    take ten minutes, past `HANG_GUARD`, when each waits for the idle heartbeat."""
    monkeypatch.setattr(rolodex_envelopes, "BACK", timedelta(days=70))
    return Passes(monkeypatch, "atlas.api.rolodex_envelopes.passed")


def rows(query: str) -> list[tuple[Any, ...]]:
    with closing(connect()) as database:
        return database.execute(query).fetchall()


def mail_read(connection: str) -> tuple[bool, str | None]:
    found = rows(
        "SELECT back_done, problem FROM rolodex_envelope_reads WHERE part = 'mail'"
        f" AND connection_id = '{connection}'"
    )
    return (bool(found[0][0]), found[0][1]) if found else (False, None)


def goes_quiet(passes: Passes) -> bool:
    """Whether the reader makes no pass for a second, once what woke it settled."""

    def none_for_a_second() -> bool:
        made = passes.count
        return quiet_for(1, lambda: passes.count > made)

    return until(none_for_a_second)


def test_an_idle_engine_reads_an_outlook_mailbox_back_without_stopping_between_pages(
    rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft, passes: Passes
) -> None:
    connection = connect_microsoft(rpc, browser, fake_microsoft, "dana@contoso.com")
    until(lambda: mail_read(connection)[0])

    assert goes_quiet(passes)


def test_a_refused_mailbox_is_left_alone_between_tries(
    rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft, passes: Passes
) -> None:
    fake_microsoft.answer("GET", INBOX, {"error": {"code": "ErrorInternal"}}, status=500)
    connection = connect_microsoft(rpc, browser, fake_microsoft, "dana@contoso.com")
    until(lambda: mail_read(connection)[1])

    assert goes_quiet(passes)
    assert len(fake_microsoft.calls(INBOX)) == 1


def mailbox_of_150(fake_google: FakeGoogle) -> None:
    fake_google.mailbox("dana@example.com").add(
        *(
            Mail(
                f"t-{n}",
                sender=f"Person {n} <person{n}@company{n}.com>",
                to="dana@example.com",
                subject=f"Hello {n}",
                received=int((NOW - timedelta(hours=n + 1)).timestamp() * 1000),
            )
            for n in range(150)
        )
    )


def test_an_account_removed_between_pages_leaves_the_reader_quiet(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, clock: MovableClock, passes: Passes
) -> None:
    mailbox_of_150(fake_google)
    connection = connect_google(rpc, browser, fake_google, "dana@example.com")
    until(lambda: rows("SELECT count(*) FROM rolodex_items") == [(100,)])

    rpc.call("connection.remove", {"connection_id": connection})
    clock.now += timedelta(minutes=1)

    assert goes_quiet(passes)
