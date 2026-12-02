"""A card's heading as Atlas wrote it is kept tidied, or refused: never an address, a machine word,
Atlas as its subject, or a dollar figure written nowhere in what the card came from."""

import pytest

from atlas.store.card_headings import MOST_CHARS, checked, other_money, source_of

CHAT = "Priya: the pilot is $30,000 for the year. Globex renewal is 12.5k. Seats: 25."


def test_a_good_heading_is_kept_as_written() -> None:
    assert checked("Reply to Priya to lock in the $30k pilot", CHAT) == (
        "Reply to Priya to lock in the $30k pilot"
    )


@pytest.mark.parametrize(
    ("written", "kept"),
    [
        ("**Reply to Priya** about the pilot.", "Reply to Priya about the pilot"),
        ("move the Globex call — Friday works", "Move the Globex call, Friday works"),
        ("  Tell   #deals the pilot is signed!  ", "Tell #deals the pilot is signed"),
        ("### Reply to Priya", "Reply to Priya"),
        ("Priya’s team wants the SOC 2 report", "Priya's team wants the SOC 2 report"),
    ],
)
def test_marks_dashes_and_stops_are_tidied(written: str, kept: str) -> None:
    assert checked(written, CHAT) == kept


def test_a_heading_past_its_length_is_refused_never_cut() -> None:
    long = "Send Priya the revised pilot terms with the security review notes and the SOC 2 report"

    assert len(long) > MOST_CHARS
    assert checked(long, CHAT) is None


def test_a_number_that_isnt_money_never_vouches_for_a_dollar_figure() -> None:
    chat = "The review is on Oct 14 at 2:30 with 25 people."

    for invented in ("$14", "$2", "$25"):
        assert checked(f"Close the {invented} add-on", chat) is None, invented
    assert checked("Close the $1,200 add-on", "It costs 1,200 a year.") == (
        "Close the $1,200 add-on"
    )


@pytest.mark.parametrize(
    "written",
    [
        "Email priya@acme.com about the pilot",
        "Open https://acme.com/pilot",
        "Atlas drafted a reply to Priya",
        "Pending reply to Priya",
        "Approval needed for the Priya email",
        "",
        "   ",
        None,
        42,
    ],
)
def test_what_cant_be_tidied_is_refused(written: object) -> None:
    assert checked(written, CHAT) is None


@pytest.mark.parametrize(
    "written",
    [
        "Reply to Priya to lock in the $30,000 pilot",
        "Reply to Priya to lock in the $30k pilot",
        "Renew Globex at $12.5k",
        "Renew Globex at $12,500",
        # Rounded as written: 12.5k is about $13k.
        "Renew Globex at $13k",
    ],
)
def test_a_dollar_figure_written_in_the_chat_is_kept(written: str) -> None:
    assert checked(written, CHAT) == written


@pytest.mark.parametrize(
    "written",
    [
        "Reply to Priya to lock in the $50k pilot",
        "Reply to Priya to lock in the $3k pilot",
        "Renew Globex at $14k",
        "Close the $1.2M Acme deal",
    ],
)
def test_a_dollar_figure_written_nowhere_refuses_the_heading(written: str) -> None:
    assert checked(written, CHAT) is None


def test_a_cards_numbers_never_vouch_for_a_dollar_figure() -> None:
    # A $1,299.00 purchase keeps its amount in cents, its pay button's number and a balance.
    payload = {
        "amount": {"amount_minor": 129900, "display": "$1,299.00", "currency": "USD"},
        "pay_with": 42,
        "balance": 1200,
    }
    source = source_of("Buy the SaaStr pass", payload, "")

    assert checked("Buy the $1,299 SaaStr pass", source) == "Buy the $1,299 SaaStr pass"
    for invented in ("$129,900", "$130k", "$42", "$1,200"):
        assert checked(f"Buy the {invented} SaaStr pass", source) is None, invented


def test_a_dollar_figure_on_money_in_another_currency_is_refused() -> None:
    payload = {"amount": {"display": "€1,299.00", "currency": "EUR"}}
    source = source_of("Buy the pass", payload, "")

    assert other_money(payload)
    assert checked("Buy the $1,299 pass", source, other_currency=True) is None
    assert checked("Buy the SaaStr pass", source, other_currency=True) == "Buy the SaaStr pass"
