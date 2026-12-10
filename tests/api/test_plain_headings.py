"""A card Atlas gave no heading says what it does from its own fields, never empty, never a raw id
or Atlas's own name for a change."""

from types import SimpleNamespace
from typing import Any, cast

import pytest
from pydantic import BaseModel

from atlas.api.contracts.approval_bodies import (
    AppActionCardBody,
    AppLaunchCardBody,
    BrowserCardBody,
    CalendarCardBody,
    CampaignCardBody,
    CreditSpendCardBody,
    CrmCardBody,
    EmailCardBody,
    FinanceCardBody,
    NoteCardBody,
    PurchaseCardBody,
    QuoteCardBody,
    RequestCardBody,
    RuleCardBody,
    SlackCardBody,
    TextCardBody,
)
from atlas.api.contracts.approvals import ApprovalCard
from atlas.api.kind_views import plain_heading

PARTS = {
    "email": "email.send",
    "calendar": "calendar.change",
    "slack": "slack.send",
    "note": "notes.append",
    "text_message": "imessage.send",
    "crm": "crm.change",
    "browser": "browser.send",
    "spend": "credits.spend",
    "app_action": "credits.spend",
    "campaign": "instantly.send",
    "app_launch": "app.launch",
    "finance": "finance.write",
    "purchase": "finance.buy",
    "request": "google.request",
    "rule": "rule.change",
    "quote": "sales.quote",
}

BODY_TYPES: dict[str, type[BaseModel]] = {
    "email": EmailCardBody,
    "calendar": CalendarCardBody,
    "slack": SlackCardBody,
    "note": NoteCardBody,
    "text_message": TextCardBody,
    "crm": CrmCardBody,
    "browser": BrowserCardBody,
    "spend": CreditSpendCardBody,
    "app_action": AppActionCardBody,
    "campaign": CampaignCardBody,
    "app_launch": AppLaunchCardBody,
    "finance": FinanceCardBody,
    "purchase": PurchaseCardBody,
    "request": RequestCardBody,
    "rule": RuleCardBody,
    "quote": QuoteCardBody,
}


def body_for(kind: str, fields: dict[str, Any]) -> BaseModel:
    [(name, value)] = fields.items()
    body_type = BODY_TYPES[name]
    if body_type is RequestCardBody:
        return body_type.model_construct(kind=kind, **{name: value})
    return body_type.model_construct(**{name: value})


def card(summary: str = "The summary", **fields: Any) -> ApprovalCard:
    [kind] = {PARTS[name] for name in fields}
    return cast(
        ApprovalCard,
        SimpleNamespace(
            kind=kind,
            summary=summary,
            account="user@example.com",
            body=body_for(kind, fields),
        ),
    )


def ns(**fields: Any) -> SimpleNamespace:
    return SimpleNamespace(**fields)


@pytest.mark.parametrize(
    ("shown", "heading"),
    [
        (
            card(email=ns(replying_to=ns(sender="Priya Shah <priya@acme.com>", mine=False), to=[])),
            "Reply to Priya Shah",
        ),
        (
            card(
                email=ns(
                    replying_to=ns(sender="User <USER@example.com>", mine=True),
                    to=["Priya Shah <priya@acme.com>", "dana@acme.com"],
                )
            ),
            "Reply to Priya Shah and dana@acme.com",
        ),
        (card(email=ns(replying_to=None, to=["priya@acme.com"])), "Email priya@acme.com"),
        (card(email=ns(replying_to=None, to=["a@x.com", "b@x.com"])), "Email a@x.com and b@x.com"),
        (
            card(email=ns(replying_to=None, to=["a@x.com", "b@x.com", "c@x.com"])),
            "Email a@x.com and 2 others",
        ),
        (
            card(
                calendar=ns(
                    declines=False,
                    action="create",
                    title="Pilot kickoff",
                    attendees=["elena@c.com"],
                    response=None,
                )
            ),
            "Invite elena@c.com to Pilot kickoff",
        ),
        (
            card(
                calendar=ns(
                    declines=False, action="create", title="Focus", attendees=[], response=None
                )
            ),
            "Book Focus",
        ),
        (
            card(
                calendar=ns(
                    declines=False,
                    action="cancel",
                    title="Demo",
                    attendees=["a@x.com"],
                    response=None,
                )
            ),
            "Cancel Demo",
        ),
        (
            card(
                calendar=ns(
                    declines=False, action="respond", title="QBR", attendees=[], response="declined"
                )
            ),
            "Decline QBR",
        ),
        (
            card(slack=ns(destination=ns(label="#deals", kind="channel"), thread=None)),
            "Post in #deals",
        ),
        (
            card(slack=ns(destination=ns(label="#deals", kind="channel"), thread=ns())),
            "Reply in #deals",
        ),
        (
            card(slack=ns(destination=ns(label="DM with Priya Rao", kind="dm"), thread=None)),
            "Message Priya Rao",
        ),
        (
            card(text_message=ns(to="Acme deal", group=True, people=["+1415", "+1650"])),
            "Text the Acme deal group",
        ),
        (
            card(text_message=ns(to="+1415, +1650", group=True, people=["+1415", "+1650"])),
            "Text the group with +1415 and +1650",
        ),
        (card(text_message=ns(to="Rosa", group=False, people=["Rosa"])), "Text Rosa"),
        (card(crm=ns(name="Acme pilot", crm="HubSpot")), "Update Acme pilot in HubSpot"),
        (
            card(spend=ns(action="Get work emails", count=40, unit="people", app="Apollo")),
            "Get work emails for 40 people in Apollo",
        ),
        (card(app_action=ns(action="Email-Finder", app="Hunter")), "Run email finder in Hunter"),
        (
            card(campaign=ns(action="launch", campaign="Q4 outreach", people=120, adding=[])),
            "Launch “Q4 outreach” to 120 people",
        ),
        (
            card(purchase=ns(item="SaaStr ticket", merchant="SaaStr")),
            "Buy SaaStr ticket from SaaStr",
        ),
    ],
)
def test_a_card_says_what_it_does_from_its_fields(shown: ApprovalCard, heading: str) -> None:
    assert plain_heading(shown) == heading


@pytest.mark.parametrize("kind", ["browser", "app_launch", "finance"])
def test_a_card_whose_fields_would_read_as_ids_says_its_summary(kind: str) -> None:
    assert plain_heading(card("InMail to Rosa Lima", **{kind: ns()})) == "InMail to Rosa Lima"


def test_cancelling_someone_elses_meeting_says_it_declines() -> None:
    change = ns(declines=True, action="cancel", title="Vendor sync", attendees=[], response=None)

    assert plain_heading(card(calendar=change)) == "Decline Vendor sync"


def test_people_are_named_as_the_rolodex_knows_them() -> None:
    names = {"priya@acme.com": "Priya Shah", "elena@contoso.com": "Elena Ruiz"}.get
    email = card(email=ns(replying_to=None, to=["priya@acme.com"]))
    invite = card(
        calendar=ns(declines=False, action="create", title="Pilot", attendees=["elena@contoso.com"])
    )

    assert plain_heading(email, lambda a: names(a) or a) == "Email Priya Shah"
    assert plain_heading(invite, lambda a: names(a) or a) == "Invite Elena Ruiz to Pilot"
