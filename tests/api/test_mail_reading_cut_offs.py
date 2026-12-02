"""Gmail reading under the step's time bound (ESO-384): a page of new mail too slow for one check
is read across checks, each email kept as it is read, and a check cut off is logged."""

import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.integrations.mail_types import MailThread
from tests.api.google_accounts import connect_google
from tests.api.model_calls import wait_calls
from tests.api.rpc import Rpc
from tests.api.test_source_observers import gmail_tells_atlas
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_data import Mail
from tests.waits import HANG_GUARD, until


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def test_a_page_of_mail_too_slow_to_read_in_one_check_is_read_across_checks(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # ESO-384: a page of new mail whose reads together outlast a check was cut off, kept nothing,
    # and was read again from its start, forever.
    import asyncio
    from collections import Counter
    from contextlib import closing

    from atlas.api import source_observers
    from atlas.connections import mail
    from atlas.store import db
    from tests.api.proactive_cases_sources import rows, spare_replies

    fake_openai.reply("Connected account reviewed privately; no useful result.")
    account = connect_google(rpc, browser, fake_google, "dana@acme.com")
    wait_calls(rpc, fake_openai, 1)
    monkeypatch.setattr(source_observers, "STEP_WITHIN", 3.0)
    tried: list[str] = []

    class SlowForTheReader:
        """The mail module as the reader sees it: its thread reads are slow and counted; a
        Wake-up's own read of the thread is neither."""

        def __getattr__(self, name: str) -> Any:
            return getattr(mail, name)

        async def read_thread(self, reach: Any, thread_id: str) -> MailThread:
            tried.append(thread_id)
            await asyncio.sleep(0.3)
            return await mail.read_thread(reach, thread_id)

    monkeypatch.setattr(source_observers, "mail", SlowForTheReader())
    emails = [f"thread-{number}" for number in range(12)]
    spare_replies(fake_openai, len(emails))
    received = int(clock().timestamp() * 1000)
    fake_google.mailbox("dana@acme.com").add(
        *(
            Mail(
                thread,
                sender="Customer <buyer@customer.com>",
                subject=f"Question {number}",
                text="Can you send the pricing?",
                received=received + number,
            )
            for number, thread in enumerate(emails)
        )
    )
    gmail_tells_atlas(account, clock)

    def read_through() -> bool:
        with closing(db.connect()) as database:
            position = database.execute(
                "SELECT cursor, problem FROM source_positions "
                "WHERE connection_id=? AND product='mail'",
                (account,),
            ).fetchone()
        return position == (None, None) and len(rows("mail.changed")) == len(emails)

    deadline = time.monotonic() + HANG_GUARD
    while not read_through():
        assert time.monotonic() < deadline, (Counter(tried), len(rows("mail.changed")))
        time.sleep(0.05)
    assert sorted(row["context"]["message"]["thread_id"] for row in rows("mail.changed")) == sorted(
        emails
    )
    assert set(Counter(tried).values()) == {1}, "an email kept in an earlier check isn't read again"


def test_a_cut_off_mail_check_is_logged_and_an_error_once_it_keeps_being_cut_off(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    import asyncio
    import logging

    from atlas.api import source_observers
    from atlas.connections import mail

    fake_openai.reply("Connected account reviewed privately; no useful result.")
    account = connect_google(rpc, browser, fake_google, "dana@acme.com")
    wait_calls(rpc, fake_openai, 1)
    monkeypatch.setattr(source_observers, "STEP_WITHIN", 0.5)

    asked: list[str] = []

    async def never_answers(reach: Any, thread_id: str) -> MailThread:
        asked.append(thread_id)
        await asyncio.Event().wait()
        raise AssertionError("unreachable")

    monkeypatch.setattr(mail, "read_thread", never_answers)
    fake_google.mailbox("dana@acme.com").add(
        Mail(
            "stuck",
            sender="buyer@customer.com",
            subject="Pilot PO",
            text="The PO.",
            received=int(clock().timestamp() * 1000),
        )
    )
    caplog.set_level(logging.WARNING, logger="atlas.api.source_observers")
    gmail_tells_atlas(account, clock)

    def cut_offs() -> list[tuple[int, str]]:
        return [
            (record.levelno, record.getMessage())
            for record in caplog.records
            if record.name == "atlas.api.source_observers"
            and "step mail of a google connection was cut off" in record.getMessage()
        ]

    # A check stuck on and on is retried while its wake is due; only its first two cut-offs
    # are worth a line at WARNING or above, so a stuck spell can't flood the logs.
    until(lambda: len(asked) >= 4)
    levels = [level for level, _ in cut_offs()]
    assert levels == [logging.WARNING, logging.ERROR], cut_offs()


def test_a_mail_check_that_reads_on_clears_an_earlier_cut_off(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A cut-off's problem stayed on the mail row while later checks read on, so the account read
    # as interrupted and the next cut-off was logged as stuck though reading had moved on.
    import asyncio
    from contextlib import closing

    from atlas.api import source_observers
    from atlas.connections import mail
    from atlas.store import db
    from tests.api.proactive_cases_sources import rows, spare_replies

    fake_openai.reply("Connected account reviewed privately; no useful result.")
    account = connect_google(rpc, browser, fake_google, "dana@acme.com")
    wait_calls(rpc, fake_openai, 1)
    monkeypatch.setattr(source_observers, "STEP_WITHIN", 3.0)
    reads = mail.read_thread
    asked: list[str] = []

    async def first_hangs_then_slow(reach: Any, thread_id: str) -> MailThread:
        asked.append(thread_id)
        if len(asked) == 1:
            await asyncio.Event().wait()
        await asyncio.sleep(0.3)
        return await reads(reach, thread_id)

    monkeypatch.setattr(mail, "read_thread", first_hangs_then_slow)
    emails = [f"thread-{number}" for number in range(20)]
    spare_replies(fake_openai, len(emails))
    received = int(clock().timestamp() * 1000)
    fake_google.mailbox("dana@acme.com").add(
        *(
            Mail(
                thread,
                sender="Customer <buyer@customer.com>",
                subject=f"Question {number}",
                text="Can you send the pricing?",
                received=received + number,
            )
            for number, thread in enumerate(emails)
        )
    )
    gmail_tells_atlas(account, clock)

    def problem() -> str | None:
        with closing(db.connect()) as database:
            row = database.execute(
                "SELECT problem FROM source_positions WHERE connection_id=? AND product='mail'",
                (account,),
            ).fetchone()
        return row[0] if row else None

    until(lambda: problem() is not None)
    deadline = time.monotonic() + HANG_GUARD
    while problem() is not None:
        assert time.monotonic() < deadline
        time.sleep(0.05)
    assert len(rows("mail.changed")) < len(emails), "cleared by a check that read on, not the end"
