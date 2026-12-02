"""The floor under an email, Slack message or text Atlas would send now with no draft card
(`floor.send_clear`): more than 10 people, an attachment, a link to a private file, a campaign's
footer, or a message notifying a whole channel keep the card, whatever a rule says; a text goes
with none only to one person over iMessage, words alone."""

from typing import Any

import pytest

from atlas.store import action_permissions
from atlas.store.approvals import Card
from atlas.tools.action_decision.floor import (
    clear_of_floor,
    command_clear,
    send_clear,
    site_send_clear,
)

type Json = dict[str, Any]

EMAIL: Json = {"to": ["sam@acme.com"], "cc": [], "bcc": [], "body": "Hi Sam", "attachments": []}
SLACK: Json = {
    "destination": {"channel_id": "C0DEALS", "kind": "channel", "members": 2},
    "text": "The pilot is signed.",
    "files": [],
}


def test_a_short_email_to_one_person_is_clear() -> None:
    assert send_clear("email.send", EMAIL)


def test_an_email_reaching_eleven_people_keeps_its_card() -> None:
    ten = [f"p{n}@acme.com" for n in range(10)]
    assert send_clear("email.send", {**EMAIL, "to": ten})
    assert not send_clear("email.send", {**EMAIL, "to": ten[:6], "cc": ten[6:], "bcc": ["x@a.co"]})


def test_an_entry_that_isnt_exactly_one_address_keeps_its_card() -> None:
    """The send carries only entries that are each one address (the approval desk refuses any
    other as it sends), so the floor lets no other go: many people joined in one entry with ","
    or ";" as a mail app's To box takes them, one person written twice in one, or a name a mail
    service might widen to a list (a group, an alias)."""
    fifteen = ", ".join(f"Guest {n} <g{n}@acme.com>" for n in range(15))
    for field in ("to", "cc", "bcc"):
        assert not send_clear("email.send", {**EMAIL, field: [fifteen]})
        assert not send_clear("email.send", {**EMAIL, field: [fifteen.replace(", ", "; ")]})
    assert not send_clear("email.send", {**EMAIL, "to": ["sam@acme.com, Sam <SAM@acme.com>"]})
    assert not send_clear("email.send", {**EMAIL, "to": ["sam@acme.com; dana@acme.com"]})
    assert not send_clear("email.send", {**EMAIL, "to": ["sam@acme.com", "sales-team"]})
    assert not send_clear("email.send", {**EMAIL, "bcc": ["Everyone at Acme"]})
    assert send_clear("email.send", {**EMAIL, "to": ["Sam Lee <sam@acme.com>", "dana@acme.com"]})


def test_an_attachment_a_private_file_link_or_a_campaign_footer_keeps_its_card() -> None:
    assert not send_clear("email.send", {**EMAIL, "attachments": [{"name": "deck.pdf"}]})
    private = "The deck: https://docs.google.com/presentation/d/abc/edit"
    assert not send_clear("email.send", {**EMAIL, "body": private})
    assert not send_clear("email.send", {**EMAIL, "body": "See https://acme.sharepoint.com/x"})
    assert send_clear("email.send", {**EMAIL, "body": "See https://acme.com/pricing"})
    assert not send_clear("email.send", {**EMAIL, "footer": "Esoteria, 1 Main St"})


def test_a_private_file_link_in_an_emails_subject_keeps_its_card() -> None:
    """The subject goes to every recipient as the body does."""
    subject = "Pricing https://docs.google.com/spreadsheets/d/abc/edit"
    assert not send_clear("email.send", {**EMAIL, "subject": subject})
    assert send_clear("email.send", {**EMAIL, "subject": "Pricing for the pilot"})


def test_a_private_file_link_in_the_signature_the_email_carries_keeps_its_card() -> None:
    """The user's signature, read from their mailbox when the email was written, goes under it
    to every recipient as the body does."""
    linked = '<p>Sam</p><a href="https://drive.google.com/file/d/price-sheet/view">Prices</a>'
    assert not send_clear("email.send", {**EMAIL, "signature": linked})
    assert send_clear("email.send", {**EMAIL, "signature": "<p>Sam Lee, Esoteria</p>"})


@pytest.mark.parametrize(
    "link",
    [
        "docs.google.com/document/d/abc/edit",
        "http://drive.google.com/file/d/abc/view",
        "www.dropbox.com/s/deck",
        "DOCS.GOOGLE.COM/spreadsheets/d/abc",
        "acme.sharepoint.com/sites/deals/deck.pptx",
        "(see notion.so/acme/pilot-plan)",
        # A shortened link hides where it goes, which may be a private file.
        "bit.ly/3xYzAb",
        "https://tinyurl.com/pilot-deck",
    ],
)
def test_a_private_file_link_however_written_keeps_its_card(link: str) -> None:
    """Mail apps, Slack and Messages show a bare domain as a link, so a private file's link with
    no scheme hands on the file as one with it does; a shortened one can't be followed offline."""
    words = f"The plan: {link}"
    assert not send_clear("email.send", {**EMAIL, "body": words})
    assert not send_clear("email.send", {**EMAIL, "subject": words})
    assert not send_clear("slack.send", {**SLACK, "text": words})
    assert not send_clear("imessage.send", {**TEXT, "text": words})


@pytest.mark.parametrize(
    "words",
    [
        "Pricing is at acme.com/pricing",
        "Write to sam@dropbox.com or dana@acme.sharepoint.com",
        "Our sandbox.com trial and inbox.com account",
        "We moved off microsoft.com tools",
    ],
)
def test_words_naming_no_private_file_stay_clear(words: str) -> None:
    assert send_clear("email.send", {**EMAIL, "body": words})


def test_a_slack_message_to_a_big_channel_one_notifying_everyone_or_with_files_keeps_its_card() -> (
    None
):
    assert send_clear("slack.send", SLACK)
    big = {**SLACK, "destination": {**SLACK["destination"], "members": 42}}
    assert not send_clear("slack.send", big)
    unknown = {**SLACK, "destination": {**SLACK["destination"], "members": None}}
    assert not send_clear("slack.send", unknown)
    assert not send_clear("slack.send", {**SLACK, "text": "<!here> signed"})
    assert not send_clear("slack.send", {**SLACK, "files": [{"name": "deck.pdf"}]})
    assert not send_clear("slack.send", {**SLACK, "text": "https://www.dropbox.com/s/deck"})


def test_a_text_to_a_big_group_or_with_files_or_a_private_link_keeps_its_card() -> None:
    one: Json = {**TEXT, "to": "+447700900123"}
    assert send_clear("imessage.send", one)
    eleven = [f"+4477009001{n:02}" for n in range(11)]
    assert not send_clear("imessage.send", {**one, "to": None, "group": True, "people": eleven})
    assert not send_clear("imessage.send", {**one, "files": [{"name": "deck.pdf"}]})
    assert not send_clear("imessage.send", {**one, "text": "https://drive.google.com/file/d/x"})


def test_any_other_card_is_never_clear_this_way() -> None:
    assert not send_clear("notes.append", EMAIL)


TEXT: Json = {
    "chat_id": "42",
    "to": "+15551234567",
    "group": False,
    "people": ["+15551234567"],
    "text": "See you at 3",
    "files": [],
    "service": "iMessage",
}


def test_a_text_to_one_person_over_imessage_with_words_alone_is_clear() -> None:
    assert send_clear("imessage.send", TEXT)


@pytest.mark.parametrize(
    "changed",
    [
        {"group": True, "to": None, "people": ["+15551234567", "sam@acme.com"]},
        {"files": [{"path": "~/uploads/deck.pdf"}]},
        {"service": "SMS"},
        {"service": None},
        {"to": None},
        {"text": "The deck: https://docs.google.com/presentation/d/abc/edit"},
        # Someone with no conversation yet: the Mac may send it over SMS.
        {"chat_id": None},
        # The Mac matched the person asked for to someone else's conversation.
        {"asked_for": "+525512345678"},
    ],
)
def test_a_group_a_file_sms_an_unknown_service_or_a_private_link_keeps_a_texts_card(
    changed: Json,
) -> None:
    assert not send_clear("imessage.send", {**TEXT, **changed})


def test_atlas_sharing_a_file_keeps_its_card_whatever_the_user_allows() -> None:
    """A share changes who has access (`Effects.access_change`): unlike the user's other
    reviewed writes, no level or rule lets it go without its card."""
    share = {
        "tool": "ShareFile",
        "arguments": {"file_id": "f1", "file_name": "Acme notes.docx", "expires_in_days": 7},
    }
    note = {"tool": "MacWriteNotes", "arguments": {"title": "Acme", "text": "Renews at 48,000."}}

    assert clear_of_floor("tool.action", share) is False
    assert clear_of_floor("tool.action", note) is True


@pytest.mark.parametrize(
    "button",
    [
        "Start subscription",
        "Book now",
        "Reserve a table",
        "Make a donation",
        "Purchasing options",
        "Renew plan",
        "Place order",
        "Pay now",
        "Make payments",
        "Continue to PayPal",
        "Buying options",
        "Upgrades",
    ],
)
def test_a_website_button_that_pays_or_books_keeps_its_card(button: str) -> None:
    assert not site_send_clear({"site": "Notion", "button": button})


def test_a_website_button_that_only_sends_is_clear() -> None:
    assert site_send_clear({"site": "Notion", "button": "Send invite"})


@pytest.mark.parametrize(
    "command",
    [
        "gh pr view 12",
        "gh issue list --label bug",
        "gh api repos/acme/app/pulls",
        "gh pr merge 12 --squash",
        "npm install",
        "npm run build",
        "npm access ls-packages",
        "glab mr list",
    ],
)
def test_an_everyday_cli_command_is_clear_of_the_floor(command: str) -> None:
    assert command_clear(command)


@pytest.mark.parametrize(
    "command",
    [
        "gh repo delete acme/app --yes",
        "gh -R acme/app issue delete 5",
        "gh api -X DELETE repos/acme/app/branches/main/protection",
        "gh api orgs/acme/memberships/bob -X PUT",
        "gh api repos/acme/app -X PATCH -f visibility=public",
        "gh repo edit acme/app --visibility public",
        "glab repo delete acme/app --yes",
        "npm unpublish @acme/widget --force",
        "npm owner add someone @acme/widget",
        "npm access public @acme/widget",
    ],
)
def test_a_cli_command_that_deletes_or_changes_access_is_not_clear(command: str) -> None:
    assert not command_clear(command)


def _kept(kind: Any, tool: str) -> Card:
    """A card kept before its tool was renamed: its payload names the tool as it was then."""
    return Card(
        id="card-1",
        session_id="session-1",
        tool_call_id="call-1",
        connection_id="gmail-1",
        account="vivek@esoteria.ai",
        kind=kind,
        payload={"tool": tool, "arguments": {**EMAIL, "send_now": True}, "reason": "Unasked."},
        proposed_payload=None,
        summary="Email to sam@acme.com",
        status="pending",
        problem=None,
        result_id=None,
        result_link=None,
        outcome=None,
        created_at=1.0,
        decided_at=None,
    )


def test_a_card_kept_under_an_old_send_name_is_its_direct_send_to_the_floor_and_permissions() -> (
    None
):
    """A pending card, or an Auto Review block, keeps the tool's name as it was. Read through
    `tool_names.current_name`, an old send is the direct send it became: its permission level
    (Off included) is SendEmail's, and the floor never takes it for a write it may let go."""
    for kind in ("auto_review.action", "tool.action"):
        card = _kept(kind, "email_send")
        assert action_permissions.action_of(card) == "SendEmail"
        assert clear_of_floor(kind, card.payload) is False
    assert action_permissions.action_of(_kept("auto_review.action", "slack_send")) == (
        "SendSlackMessage"
    )
