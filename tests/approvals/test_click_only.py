"""Which cards wait for the user's click and never go by a spoken approve
(docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md)."""

from typing import Any

import pytest

from atlas.approvals.approvals import click_only
from atlas.card_kinds import CardKind
from atlas.store.card_recipients import recipients


def people(count: int) -> list[str]:
    return [f"person{n}@acme.com" for n in range(count)]


@pytest.mark.parametrize(
    "kind", ["credits.spend", "finance.write", "finance.buy", "sales.quote", "rule.change"]
)
def test_money_spending_and_rule_cards_need_a_click(kind: CardKind) -> None:
    assert click_only(kind, {})


@pytest.mark.parametrize(
    ("kind", "payload"),
    [
        ("tool.action", {"context": {"account": "Acme Billing", "effect": {"kind": "spend"}}}),
        ("browser.send", {"site": "Notion", "button": "Start subscription"}),
    ],
)
def test_an_app_call_or_website_button_that_pays_needs_a_click(
    kind: CardKind, payload: dict[str, Any]
) -> None:
    assert click_only(kind, payload)


@pytest.mark.parametrize(
    "kind",
    [
        "email.send",
        "calendar.change",
        "slack.send",
        "imessage.send",
        "crm.change",
        "notes.append",
        "browser.send",
        "tool.action",
        "google.request",
        "microsoft.request",
        "instantly.send",
        "app.launch",
        "auto_review.action",
    ],
)
def test_every_other_card_goes_by_voice(kind: CardKind) -> None:
    assert not click_only(kind, {})


def test_one_person_written_in_two_cases_is_reached_once() -> None:
    twice = [*people(10), *(each.upper() for each in people(10))]
    reached = recipients("email.send", {"to": people(10), "cc": [], "bcc": twice}, "rep@x.com")

    assert len(reached) == 10


def test_a_text_to_one_person_written_two_ways_reaches_one() -> None:
    one: dict[str, Any] = {"to": "(415) 555-0123", "people": ["+14155550123"], "group": False}

    assert recipients("imessage.send", one) == ["(415) 555-0123"]


def test_two_countries_numbers_sharing_their_last_ten_digits_are_two_people() -> None:
    # Mexico City and New Jersey: the same last ten digits, two people.
    two: dict[str, Any] = {"to": "+525512345678", "people": ["+15512345678"], "group": True}

    assert recipients("imessage.send", two) == ["+525512345678", "+15512345678"]


def test_a_number_without_its_country_matching_two_peoples_numbers_is_a_third_person() -> None:
    three: dict[str, Any] = {
        "to": "(551) 234-5678",
        "people": ["+525512345678", "+15512345678"],
        "group": True,
    }

    assert recipients("imessage.send", three) == [
        "(551) 234-5678",
        "+525512345678",
        "+15512345678",
    ]


def test_an_email_to_a_whole_header_reaches_each_person_in_it() -> None:
    reply = {"to": ["Bob <bob@x.com>, Carol <carol@y.com>"], "cc": [], "bcc": []}

    assert recipients("email.send", reply) == ["bob@x.com", "carol@y.com"]


def test_an_email_joining_addresses_with_semicolons_reaches_each_person_in_it() -> None:
    """Outlook and most mail apps take "a@x; b@x" in one To box as two people."""
    email = {"to": ["bob@x.com; Carol <carol@y.com>;"], "cc": ["dan@z.com;eve@z.com"], "bcc": []}

    assert recipients("email.send", email) == ["bob@x.com", "carol@y.com", "dan@z.com", "eve@z.com"]


def test_a_name_that_isnt_an_address_is_reached_as_written() -> None:
    email = {"to": ["dana@x.com", "sales-team"], "cc": [], "bcc": []}

    assert recipients("email.send", email) == ["dana@x.com", "sales-team"]


def test_guests_taken_off_a_meeting_count_as_reached() -> None:
    update = {
        "action": "update",
        "attendees": ["a@x.com"],
        "removed": [f"g{n}@x.com" for n in range(12)],
    }

    assert len(recipients("calendar.change", update, "rep@x.com")) == 13
