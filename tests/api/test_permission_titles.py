"""A card holding one action asks a question naming the app and the change
("Allow Atlas to update 3 HubSpot contacts?"); its summary stays the one line under it
(`.scratch/card-parity/issues/02-one-card-layout.md`)."""

from typing import Any

import pytest

from atlas import files_computer
from atlas.api.card_views import card_view
from atlas.card_kinds import CardKind
from atlas.store.approvals import Card

_NOTE: dict[str, Any] = {
    "title": "Acme pilot",
    "folder": "Notes",
    "account": "iCloud",
    "text": "Priya wants pricing by Friday.",
}
_CRM: dict[str, Any] = {
    "crm": "HubSpot",
    "subject": "deal",
    "word": "deal",
    "crm_id": "18273645",
    "name": "Acme pilot",
    "old": {"stage": "Proposal"},
    "stage": "Negotiation",
    "stages": ["Proposal", "Negotiation"],
}
_COMMENT: dict[str, Any] = {
    "tool": "linear_comment",
    "arguments": {
        "connection": "conn-1",
        "request_id": "r-1",
        "fields": {"issueId": "ENG-412", "body": "Customer wants Friday"},
    },
    "evidence": None,
    "device_id": None,
    "context": None,
}
_REQUEST: dict[str, Any] = {
    "method": "drive.permissions.create",
    "url": "https://www.googleapis.com/drive/v3/files/f-1/permissions",
    "body": {"role": "writer"},
}
_LAUNCH: dict[str, Any] = {
    "app": "Smartlead",
    "action": "start_campaign",
    "called": "campaign",
    "campaign": "q4-renewals",
    "names": {"q4-renewals": "Q4 renewals"},
    "people": None,
    "arguments": {"campaign_id": "q4-renewals"},
}

_CAMPAIGN: dict[str, Any] = {
    "action": "launch",
    "workspace": "Acme Outbound",
    "campaign": "Q4 renewals",
    "status": "draft",
    "people": 412,
    "left_out": [],
    "emails": [],
    "cc": [],
    "bcc": [],
    "sending_accounts": ["maya@acme-mail.com"],
    "schedule": [],
    "daily_limit": 60,
    "stop_on_reply": True,
}


def _card(kind: CardKind, payload: dict[str, Any], summary: str) -> Card:
    return Card(
        id="card-1",
        session_id="session-1",
        tool_call_id="call-1",
        connection_id=None,
        account="maya@northwind.io",
        kind=kind,
        payload=payload,
        proposed_payload=None,
        summary=summary,
        status="pending",
        problem=None,
        result_id=None,
        result_link=None,
        outcome=None,
        created_at=1_791_558_000.0,
        decided_at=None,
        heading="Move the pilot along",
    )


@pytest.mark.parametrize(
    ("kind", "payload", "title"),
    [
        ("crm.change", _CRM, "Allow Atlas to update Acme pilot in HubSpot?"),
        ("tool.action", _COMMENT, "Allow Atlas to comment on ENG-412 in Linear?"),
        ("notes.append", _NOTE, "Allow Atlas to add to the note Acme pilot in Notes?"),
        ("google.request", _REQUEST, "Allow Atlas to make changes in Google?"),
        ("app.launch", _LAUNCH, "Allow Atlas to launch “Q4 renewals” in Smartlead?"),
        (
            "instantly.send",
            _CAMPAIGN,
            "Allow Atlas to launch “Q4 renewals” to 412 people in Instantly?",
        ),
        # Sent from the user's Atlas mailboxes, it names no supplier.
        (
            "instantly.send",
            {**_CAMPAIGN, "atlas_mailboxes": True},
            "Allow Atlas to launch “Q4 renewals” to 412 people?",
        ),
    ],
)
def test_a_held_action_is_titled_with_a_question_naming_the_app_and_the_change(
    kind: CardKind, payload: dict[str, Any], title: str
) -> None:
    view = card_view(_card(kind, payload, summary="Move the Acme pilot to Negotiation"))

    assert view.heading == title
    assert view.summary == "Move the Acme pilot to Negotiation"


@pytest.mark.parametrize(("platform", "computer"), [(None, "Mac"), ("windows", "PC")])
def test_a_commands_card_names_the_computer_once(platform: str | None, computer: str) -> None:
    # On Windows it asked "Allow Atlas to run a command on your PC in PC?".
    files_computer.engine_reads_on(platform)
    command = {**_COMMENT, "tool": "RunComputerCommand", "arguments": {"command": "npm test"}}

    view = card_view(_card("tool.action", command, summary="npm test"))

    assert view.heading == f"Allow Atlas to run a command on your {computer}?"


def test_a_card_that_holds_no_action_keeps_atlass_heading() -> None:
    view = card_view(
        _card(
            "email.send",
            {"to": ["priya@acme.com"], "cc": [], "bcc": [], "subject": "Pilot", "body": "Hi"},
            summary="Email to priya@acme.com: Pilot",
        )
    )

    assert view.heading == "Move the pilot along"
