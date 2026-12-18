"""What the model is told of each card the user decided: its id and target, how far it got, and
the user's edits in their own words."""

import re
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from atlas.card_kinds import CardKind
from atlas.harness.approval_outcomes import outcome
from atlas.harness.rep_time import api_content
from atlas.store import saved_results
from atlas.store.approvals import Card, CardStatus
from atlas.store.card_outcomes import Cancelled, Expired, Superseded

NOW = datetime(2026, 10, 16, 9, 30, tzinfo=UTC)


def _card(
    kind: CardKind,
    status: CardStatus,
    payload: dict[str, Any],
    *,
    summary: str = "Email Lee at Acme",
    result_id: str | None = None,
    problem: str | None = None,
    proposed: dict[str, Any] | None = None,
    account: str = "dana@acme.com",
) -> Card:
    return Card(
        id="card-7",
        session_id="s",
        tool_call_id="call-1",
        connection_id="google-1",
        account=account,
        kind=kind,
        payload=payload,
        proposed_payload=proposed,
        summary=summary,
        status=status,
        problem=problem,
        result_id=result_id,
        result_link=None,
        outcome=None,
        created_at=NOW.timestamp(),
        decided_at=NOW.timestamp(),
    )


EMAIL = {"to": ["lee@acme.com"], "subject": "Renewal", "body": "Hi Lee"}


def test_a_sent_email_says_the_provider_accepted_it_with_its_receipt() -> None:
    told = outcome(_card("email.send", "sent", EMAIL, result_id="msg-42"), provider="Gmail")

    assert told.startswith("card card-7, Email Lee at Acme to lee@acme.com: ")
    assert "approved, and Gmail accepted it (receipt msg-42)" in told
    assert "confirmed done" not in told


def test_a_change_says_it_was_confirmed_done_with_what_it_made() -> None:
    card = _card(
        "calendar.change",
        "sent",
        {"action": "create", "title": "Acme call"},
        summary="Add the Acme call",
        result_id="event-9",
    )

    told = outcome(card, provider="Google")

    assert "card card-7, Add the Acme call to dana@acme.com" in told
    assert "approved, and confirmed done: what it made or changed has id event-9" in told
    assert "accepted it" not in told


def test_an_edited_card_says_what_the_user_changed_then_how_far_it_got() -> None:
    edited = {**EMAIL, "subject": "Renewal call"}
    card = _card("email.send", "sent", edited, result_id="msg-43", proposed=EMAIL)

    told = outcome(card, provider="Gmail")

    assert "approved after the user's edits (subject now Renewal call)" in told
    assert told.endswith("and Gmail accepted it (receipt msg-43)")


def test_an_edited_body_says_what_went_in_the_users_own_words() -> None:
    edited = {**EMAIL, "body": "Hi Lee, I'll loop in our CTO."}
    card = _card("email.send", "sent", edited, result_id="msg-44", proposed=EMAIL)

    told = outcome(card, provider="Gmail")

    assert "approved after the user's edits (body now \"Hi Lee, I'll loop in our CTO.\")" in told
    assert "body changed" not in told


def test_a_long_edited_body_keeps_its_start_and_says_where_the_whole_of_it_is_saved() -> None:
    body = " ".join(f"word{n}" for n in range(1_000)) + " I'll loop in our CTO."
    card = _card("email.send", "sent", {**EMAIL, "body": body}, proposed=EMAIL)

    told = outcome(card, provider="Gmail")

    assert 'body now "word0 word1' in told
    assert len(told) < 2_400
    [path] = re.findall(r"saved as (saved/\S+?\.txt)", told)
    name = path.removeprefix("saved/").removesuffix(".txt")
    assert "I'll loop in our CTO." in "\n".join(saved_results.lines(card.session_id, name))


def test_dismissed_failed_and_unknown_cards_say_so_apart() -> None:
    sent = _card("email.send", "sent", EMAIL)

    assert outcome(replace(sent, status="dismissed", decided_by="pressed")).endswith(
        ": dismissed by the user: they refused it. Don't do it yourself another way, through any"
        " connector or tool; only draft or do it again if the user explicitly asks."
    )
    assert outcome(replace(sent, status="failed", problem="Lee left Acme.")).endswith(
        ": approved, but it failed: Lee left Acme."
    )
    assert outcome(replace(sent, status="unknown", problem="Gmail didn't answer.")).endswith(
        ": approved, outcome unknown: Gmail didn't answer. It may or may not have gone: don't"
        " send or do it again yourself; check the destination first."
    )


def test_the_message_line_names_its_snapshot_and_the_decided_cards() -> None:
    sent = api_content(
        "Any news?",
        now=NOW,
        zone=None,
        connected=["dana@acme.com (Google)"],
        outcomes=["card card-7, Email Lee at Acme to lee@acme.com: dismissed by the user"],
    )

    assert "\n[Connected when sent: dana@acme.com (Google)]" in sent
    assert sent.endswith(
        "\n[Cards decided since the user's last message: card card-7, Email Lee at Acme to "
        "lee@acme.com: dismissed by the user]"
    )
    assert "rep" not in sent


def test_atlas_withdrawal_is_not_attributed_to_the_user() -> None:
    withdrawn = replace(
        _card("email.send", "dismissed", EMAIL),
        problem="Replaced by a newer reply.",
        decided_by=None,
    )
    told = outcome(withdrawn)
    assert "withdrawn by Atlas: Replaced by a newer reply." in told
    assert "dismissed by the user" not in told


def test_an_expired_card_and_one_the_users_new_message_cancelled_say_so_not_withdrawn() -> None:
    card = replace(
        _card("crm.change", "dismissed", {}, summary="Move Acme to Contract sent"),
        problem="Error: EditCrmRecord did not run.",
        decided_by=None,
    )

    expired = outcome(card, ending=Expired(1800))
    cancelled = outcome(card, ending=Cancelled())

    assert expired.endswith(
        ": expired before the user answered it: Error: EditCrmRecord did not run."
    )
    assert cancelled.endswith(
        ": cancelled by the user's new message before they answered it:"
        " Error: EditCrmRecord did not run."
    )
    assert "withdrawn" not in expired + cancelled


def test_handing_a_page_to_the_user_is_not_reported_as_an_ordinary_dismissal() -> None:
    from atlas.store.screen_hand_overs import DOING_IT_YOURSELF

    card = replace(
        _card("browser.send", "dismissed", {}), decided_by="pressed", problem=DOING_IT_YOURSELF
    )
    told = outcome(card)
    assert "dismissed by the user" not in told
    assert "Atlas didn't send it" in told


def test_a_messaging_tool_action_reports_acceptance_without_claiming_delivery() -> None:
    card = replace(
        _card("tool.action", "sent", {}, result_id="SM333"),
        outcome={"provider_accepted": "Twilio"},
    )
    told = outcome(card)
    assert "Twilio accepted it (receipt SM333); delivery not yet verified" in told
    assert "confirmed done" not in told


def test_an_uncertain_mailbox_draft_save_is_never_reported_as_an_approved_send() -> None:
    card = replace(
        _card("email.send", "unknown", EMAIL),
        outcome={"saving_to_drafts": True},
    )

    told = outcome(card)

    assert "Save to Drafts outcome unknown" in told
    assert "Check the mailbox's Drafts before saving again" in told
    assert "Nothing was sent" in told
    assert "approved" not in told


def test_a_saved_mailbox_draft_is_reported_as_saved_without_sending() -> None:
    card = replace(
        _card("email.send", "dismissed", EMAIL),
        outcome={"saving_to_drafts": True, "saved_to_drafts": "draft-42", "mailbox": "Gmail"},
        decided_by="pressed",
    )

    told = outcome(card)

    assert "saved to the mailbox's Drafts" in told
    assert "Nothing was sent" in told
    assert "refused" not in told


def test_a_superseded_card_names_its_replacement_in_the_transcript() -> None:
    card = replace(
        _card("email.send", "dismissed", EMAIL),
        problem="Superseded by a newer draft (card-99).",
        outcome={"superseded_by": "card-99"},
        decided_by=None,
    )

    told = outcome(card)

    assert told.endswith(": superseded by card card-99 (withdrawn; only the newer draft waits)")
    assert outcome(replace(card, outcome=None), ending=Superseded("card-99")) == told
