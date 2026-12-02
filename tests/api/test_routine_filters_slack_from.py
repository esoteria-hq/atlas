"""A Slack routine narrowed by who a message is from starts only on a message whose author is named
in `from`; an author outside it is turned away without asking what the message is about, and one
whose author can't be read never passes `from` but is still asked about."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.event_routine_cases import warm
from tests.api.routine_filter_cases import about_checks, ran_the_routine, slack_routine
from tests.api.routine_filter_cases import app_options as app_options
from tests.api.rpc import Rpc
from tests.api.test_slack_events import deliver, payload
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_slack import FakeSlack


@pytest.mark.parametrize(
    ("sent_by", "runs"),
    [
        (["kofi@acme.com"], False),
        (["Kofi"], False),
        (["globex.com"], False),
        (["buyer@acme.com"], True),
        (["Kofi", "acme.com"], True),
        (["buyer"], True),
    ],
)
def test_a_slack_message_starts_the_routine_only_when_its_author_is_named_in_from(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    sent_by: list[str],
    runs: bool,
) -> None:
    account = warm(rpc, browser, fake_slack, fake_openai, clock)
    routine = slack_routine(rpc, account, sent_by=sent_by)
    fake_openai.reply("Looked at the change quietly.")

    assert deliver(browser, clock, payload("Filtered")).status_code == 202

    assert ran_the_routine(rpc, fake_openai, routine, 3) is runs
    assert about_checks(fake_openai) == []


def test_an_author_outside_from_is_turned_away_without_asking_about(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = warm(rpc, browser, fake_slack, fake_openai, clock)
    routine = slack_routine(rpc, account, sent_by=["kofi@acme.com"], about="The PO")
    fake_openai.reply("Looked at the change quietly.")

    assert deliver(browser, clock, payload("Both")).status_code == 202

    assert not ran_the_routine(rpc, fake_openai, routine, 3)
    assert about_checks(fake_openai) == []


@pytest.mark.parametrize(
    ("filters", "runs"),
    [({"sent_by": ["buyer"]}, False), ({"about": "Replies about the field visit dates"}, True)],
)
def test_a_slack_message_whose_author_cant_be_read_never_passes_from_but_still_runs_about(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    filters: dict[str, Any],
    runs: bool,
) -> None:
    account = warm(rpc, browser, fake_slack, fake_openai, clock)
    routine = slack_routine(rpc, account, **filters)
    fake_slack.fail("users.info", "user_not_found")
    fake_openai.reply("Looked at the change quietly.")

    assert deliver(browser, clock, payload("Unread")).status_code == 202

    assert ran_the_routine(rpc, fake_openai, routine, 3) is runs
