"""What the model is told of each card the user decided: its id and target, how far it got, and
the user's edits in their own words."""

import re
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from atlas.card_kinds import CardKind
from atlas.harness.approval_outcomes import outcome
from atlas.store import saved_results
from atlas.store.approvals import Card, CardStatus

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


def test_a_long_edited_body_keeps_its_start_and_says_where_the_whole_of_it_is_saved() -> None:
    body = " ".join(f"word{n}" for n in range(1_000)) + " I'll loop in our CTO."
    card = _card("email.send", "sent", {**EMAIL, "body": body}, proposed=EMAIL)

    told = outcome(card, provider="Gmail")

    assert 'body now "word0 word1' in told
    assert len(told) < 2_400
    [path] = re.findall(r"saved as (saved/\S+?\.txt)", told)
    name = path.removeprefix("saved/").removesuffix(".txt")
    assert "I'll loop in our CTO." in "\n".join(saved_results.lines(card.session_id, name))


def test_atlas_withdrawal_is_not_attributed_to_the_user() -> None:
    withdrawn = replace(
        _card("email.send", "dismissed", EMAIL),
        problem="Replaced by a newer reply.",
        decided_by=None,
    )
    told = outcome(withdrawn)
    assert "withdrawn by Atlas: Replaced by a newer reply." in told
    assert "dismissed by the user" not in told


def test_handing_a_page_to_the_user_is_not_reported_as_an_ordinary_dismissal() -> None:
    from atlas.store.screen_hand_overs import DOING_IT_YOURSELF

    card = replace(
        _card("browser.send", "dismissed", {}), decided_by="pressed", problem=DOING_IT_YOURSELF
    )
    told = outcome(card)
    assert "dismissed by the user" not in told
    assert "Atlas didn't send it" in told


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
