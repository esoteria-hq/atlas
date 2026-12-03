"""Each approval card's yes says what it does, named by the engine on the card (`yes_word`): the
table in .scratch/card-system/spec.md, decision 20."""

import importlib
import pkgutil
from types import SimpleNamespace
from typing import Any, cast

import pytest

from atlas import integrations
from atlas.api.contracts.approvals import ApprovalCard
from atlas.api.kind_views import yes_key, yes_word
from atlas.integrations import finance_catalogue
from tests.api.test_plain_headings import PARTS


def card(kind: str, **fields: Any) -> ApprovalCard:
    """A card of `kind` with only `fields` set, as yes_word reads it."""
    return cast(ApprovalCard, SimpleNamespace(kind=kind, **{k: None for k in PARTS} | fields))


def ns(**fields: Any) -> SimpleNamespace:
    return SimpleNamespace(**fields)


def meeting(action: str, *, declines: bool = False, response: str | None = None) -> SimpleNamespace:
    return ns(action=action, declines=declines, response=response)


@pytest.mark.parametrize(
    ("shown", "word"),
    [
        (card("email.send", email=ns()), "Send"),
        (card("slack.send", slack=ns()), "Send"),
        (card("imessage.send", text_message=ns()), "Send"),
        (card("browser.send", browser=ns(button="Post")), "Post"),
        (card("browser.send", browser=ns(button="")), "Send"),
        (card("calendar.change", calendar=meeting("create")), "Book"),
        (card("calendar.change", calendar=meeting("update")), "Update"),
        (card("calendar.change", calendar=meeting("cancel")), "Cancel meeting"),
        (card("calendar.change", calendar=meeting("cancel", declines=True)), "Decline"),
        (card("calendar.change", calendar=meeting("respond", response="accepted")), "Accept"),
        (card("calendar.change", calendar=meeting("respond", response="declined")), "Decline"),
        (card("calendar.change", calendar=meeting("respond", response="tentative")), "Maybe"),
        (card("crm.change", crm=ns()), "Update"),
        (card("notes.append", note=ns()), "Add to note"),
        (card("credits.spend", spend=ns()), "Spend credits"),
        (card("credits.spend", app_action=ns()), "Spend credits"),
        (card("instantly.send", campaign=ns()), "Launch"),
        (card("app.launch", app_launch=ns()), "Launch"),
        (card("finance.buy", purchase=ns()), "Buy"),
        (card("finance.write", finance=ns(action="invoice_send")), "Send invoice"),
        (card("finance.write", finance=ns(action="refund")), "Refund"),
        (card("finance.write", finance=ns(action="memo_set")), "Save memo"),
        (card("google.request", request=ns()), "Run"),
        (card("microsoft.request", request=ns()), "Run"),
        (card("sales.quote", quote=ns(renewing=None)), "Pay and start"),
        (card("sales.quote", quote=ns(renewing=ns())), "Pay and renew"),
    ],
)
def test_the_yes_says_what_the_card_does(shown: ApprovalCard, word: str) -> None:
    assert yes_word(shown) == word


def test_every_money_app_change_names_what_it_does() -> None:
    catalogues = [
        value
        for found in pkgutil.iter_modules(integrations.__path__)
        for value in vars(importlib.import_module(f"atlas.integrations.{found.name}")).values()
        if isinstance(value, finance_catalogue.Catalogue)
    ]
    changes = {a.name for c in catalogues for a in c.actions if a.kind == "change"}

    assert len(changes) > 20
    assert sorted(changes - finance_catalogue.YES.keys()) == []


def email(to: list[str], cc: list[str] | None = None, bcc: list[str] | None = None) -> Any:
    return ns(to=to, cc=cc or [], bcc=bcc or [])


def slack(label: str, kind: str) -> Any:
    return ns(destination=ns(label=label, kind=kind))


def text(to: str, people: list[str], group: bool = False) -> Any:
    return ns(to=to, people=people, group=group)


ROLODEX = {"sam@acme.com": "Sam Lee", "priya@acme.com": "Priya Shah"}
PHONE, PHONE_2 = "+1 555 0100", "+1 555 0101"


@pytest.mark.parametrize(
    ("shown", "key"),
    [
        (card("email.send", email=email(["sam@acme.com"])), "Send to Sam"),
        (card("email.send", email=email(["Dana Ruiz <dana@acme.com>"])), "Send to Dana"),
        (card("email.send", email=email(["ops@acme.com"])), "Send to ops@acme.com"),
        (
            card("email.send", email=email(["sam@acme.com"], ["priya@acme.com"])),
            "Send to Sam and Priya",
        ),
        (
            card("email.send", email=email(["sam@acme.com"], ["a@x.io"], ["b@x.io"])),
            "Send to Sam and 2 others",
        ),
        (card("slack.send", slack=slack("#acme-deal", "channel")), "Send to #acme-deal"),
        (card("slack.send", slack=slack("DM with Priya Shah", "dm")), "Send to Priya"),
        (
            card("slack.send", slack=slack("Priya Shah, Sam Lee, Dana Ruiz", "group_dm")),
            "Send to Priya and 2 others",
        ),
        (card("imessage.send", text_message=text(PHONE, [PHONE])), f"Send to {PHONE}"),
        (
            card("imessage.send", text_message=text("Deal team", [PHONE, PHONE_2], True)),
            "Send to Deal team",
        ),
        (
            card(
                "imessage.send",
                text_message=text(f"{PHONE}, {PHONE_2}", [PHONE, PHONE_2], True),
            ),
            f"Send to {PHONE} and {PHONE_2}",
        ),
    ],
)
def test_a_send_key_names_who_it_reaches(shown: ApprovalCard, key: str) -> None:
    assert yes_key(shown, lambda address: ROLODEX.get(address, address)) == key


OWN = frozenset({"dana@acme.com", "dana.ruiz@example.com"})


@pytest.mark.parametrize(
    ("shown", "key"),
    [
        (card("email.send", email=email(["sam@acme.com"], ["dana@acme.com"])), "Send to Sam"),
        (
            card("email.send", email=email(["sam@acme.com"], [], ["Dana <DANA.RUIZ@example.com>"])),
            "Send to Sam",
        ),
        (
            card(
                "email.send",
                email=email(["sam@acme.com"], ["priya@acme.com", "dana@acme.com"], ["a@x.io"]),
            ),
            "Send to Sam and 2 others",
        ),
        (card("email.send", email=email(["dana@acme.com"])), None),
    ],
)
def test_a_send_key_never_counts_the_user_among_who_it_reaches(
    shown: ApprovalCard, key: str | None
) -> None:
    # A copy to the user's own address, the account it sends from or another of theirs, reaches
    # nobody else: "and 1 other" was the user.
    assert yes_key(shown, lambda address: ROLODEX.get(address, address), OWN) == key


@pytest.mark.parametrize(
    "shown",
    [
        card("calendar.change", calendar=meeting("create")),
        card("crm.change", crm=ns()),
        card("browser.send", browser=ns(button="Post")),
        card("email.send", email=email([])),
    ],
)
def test_a_key_that_reaches_nobody_by_name_says_the_yes_word(shown: ApprovalCard) -> None:
    assert yes_key(shown, lambda address: address) is None


def test_a_ramp_purchase_key_names_its_amount() -> None:
    bought = card(
        "finance.buy",
        purchase=ns(provider="ramp", amount=ns(display="$1,188.00")),
    )

    assert yes_key(bought, lambda address: address) == "Buy $1,188.00"


def test_a_link_purchase_has_no_key_of_its_own() -> None:
    # Link asks the user itself: the card has only Cancel.
    bought = card("finance.buy", purchase=ns(provider="link", amount=ns(display="$59.00")))

    assert yes_key(bought, lambda address: address) is None
