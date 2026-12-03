"""The Rolodex's first fill settles each person it gave an outcome, however it wrote their heading
and however many of their threads it read, and is never handed people whose mail only a machine
or someone else sent them (live 2026-11-08: 234 of 523 people given up on a profile)."""

from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google
from tests.api.rolodex_readings import (
    PRIYA_PAGE,
    READ_PRIYA,
    log_heading,
    mail_from_priya,
    readings,
    to_read,
    wait_until,
)
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.google_data import Mail


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(datetime(2026, 10, 9, 3, 0, tzinfo=UTC))


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"rolodex_readings", "rolodex_envelopes"}}


def _ms(at: datetime) -> int:
    return int(at.timestamp() * 1000)


def test_a_not_kept_heading_naming_the_person_by_name_and_address_settles_them(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    """Live 2026-11-08 226 of the 234 people given up on had a heading written as
    `Name <address>: why`, which settling never matched."""
    mail_from_priya(fake_google)
    fake_openai.reply(READ_PRIYA)
    fake_openai.reply(
        log_heading("Priya Shah <priya@northwind.com>: an airline's help desk", kind="not kept")
    )
    fake_openai.reply("Read Priya: not kept.")

    connect_google(rpc, browser, fake_google, "dana@example.com")

    wait_until(lambda: to_read() == [("priya@northwind.com", "not_kept", 0, 0)])


def test_a_page_written_from_part_of_someones_mail_settles_them(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    mail_from_priya(fake_google)
    fake_google.mailbox("dana@example.com").add(
        Mail(
            "t-older",
            sender="Priya Shah <priya@northwind.com>",
            to="dana@example.com",
            subject="Intro",
            received=_ms(datetime(2026, 9, 1, 9, 0, tzinfo=UTC)),
        )
    )
    fake_openai.reply(READ_PRIYA)
    fake_openai.reply(
        ToolCall(
            "UpdateRolodex",
            {
                "action": "write",
                "files": [{"path": "people/priya-shah.md", "text": PRIYA_PAGE}],
                "why": "first fill",
            },
        )
    )
    fake_openai.reply("Read Priya's newest thread; her page is written.")

    connect_google(rpc, browser, fake_google, "dana@example.com")

    wait_until(lambda: to_read() == [("priya@northwind.com", "kept", 0, 0)])


def test_mail_only_a_machine_or_someone_else_sent_them_hands_no_one_to_the_first_fill(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    """Live 2026-11-08 the first fill read 893 threads of 435 people it then didn't keep: an
    invitation's 38 guests, a payment service's notices, a machine's list of recipients."""
    mail_from_priya(fake_google)
    at = _ms(datetime(2026, 10, 6, 9, 0, tzinfo=UTC))
    fake_google.mailbox("dana@example.com").add(
        Mail(
            "t-invite",
            sender="Tushar Vora <tushar@bharatgen.com>",
            to=(
                "dana@example.com, Venkat <venkat.example@gmail.com>, "
                "Pooja <pooja.example@gmail.com>"
            ),
            subject="Updated invitation: Weekly sync",
            received=at,
        ),
        Mail(
            "t-paypal",
            sender="PayPal <service@paypal.com>",
            to="dana@example.com",
            subject="Your receipt",
            labels=("CATEGORY_UPDATES",),
            received=at,
        ),
        Mail(
            "t-forum",
            sender="Ravi <ravi@forum.dev>",
            to="dana@example.com",
            subject="New reply in your thread",
            labels=("CATEGORY_FORUMS",),
            received=at,
        ),
        Mail(
            "t-outreach",
            sender="Dana <dana@example.com>",
            to="Akshay <akshay@microsoft.com>",
            cc="Kiran <kiran@microsoft.com>",
            subject="Intro",
            labels=("SENT",),
            received=at,
        ),
    )
    fake_openai.reply("Read them.")

    connect_google(rpc, browser, fake_google, "dana@example.com")

    wait_until(lambda: len(readings(fake_openai)) == 1)
    (first,) = readings(fake_openai)
    handed = {line.split(">")[0].split("<")[-1] for line in first.split("\n") if "### " in line}
    assert handed == {
        "priya@northwind.com",
        "tushar@bharatgen.com",
        "akshay@microsoft.com",
        "kiran@microsoft.com",
    }


def test_a_persons_mail_in_gmails_updates_tab_is_read_when_the_user_wrote_to_them(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    """A prospect writing through their company's CRM lands in Updates, tabs on or off: the
    user wrote to them, so that mail is theirs to read, whichever came first."""
    fake_google.mailbox("dana@example.com").add(
        Mail(
            "t-intro",
            sender="Dana <dana@example.com>",
            to="Meera Iyer <meera@lumora.io>",
            subject="Intro",
            labels=("SENT",),
            received=_ms(datetime(2026, 9, 1, 9, 0, tzinfo=UTC)),
        ),
        Mail(
            "t-inquiry",
            sender="Meera Iyer <meera@lumora.io>",
            to="dana@example.com",
            subject="Pricing for 40 seats",
            labels=("CATEGORY_UPDATES",),
            received=_ms(datetime(2026, 10, 6, 9, 0, tzinfo=UTC)),
        ),
    )
    fake_openai.reply("Read them.")

    connect_google(rpc, browser, fake_google, "dana@example.com")

    wait_until(lambda: len(readings(fake_openai)) == 1)
    (first,) = readings(fake_openai)
    assert "### Meera Iyer <meera@lumora.io>" in first
    assert "`t-inquiry`" in first and "`t-intro`" in first
