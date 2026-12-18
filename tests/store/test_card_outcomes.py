"""What became of a card, decided once from its stored state: every kind in every state it can be
stored in, and why Atlas withdrew a card read from what was kept, never from its words."""

from contextlib import closing
from typing import Any, get_args

import pytest

from atlas.card_kinds import CardKind
from atlas.store import approvals, card_cancellations, card_expiries, email_draft_saves, sessions
from atlas.store.approvals import Card, CardStatus, DecidedBy
from atlas.store.card_outcomes import (
    Cancelled,
    Ending,
    Expired,
    Outcome,
    SavedToDrafts,
    SavingToDrafts,
    Superseded,
    card_outcome,
    endings,
    mark_superseded,
)
from atlas.store.db import connect

KINDS: tuple[CardKind, ...] = get_args(CardKind.__value__)
HELD = {
    "google.request",
    "microsoft.request",
    "crm.change",
    "notes.append",
    "instantly.send",
    "app.launch",
    "tool.action",
    "auto_review.action",
    "mac_app.use",
    "screen_control.lease",
}


def _card(
    kind: CardKind,
    status: CardStatus,
    *,
    by: DecidedBy | None = None,
    outcome: dict[str, Any] | None = None,
) -> Card:
    return Card(
        id="card-1",
        session_id="chat",
        tool_call_id="call-1",
        connection_id=None,
        account="sam@acme.com",
        kind=kind,
        payload={},
        proposed_payload=None,
        summary="Move the Acme pilot",
        status=status,
        problem=None,
        result_id=None,
        result_link=None,
        outcome=outcome,
        created_at=1.0,
        decided_at=None if status == "pending" else 2.0,
        decided_by=by,
    )


STATES: dict[str, tuple[CardStatus, DecidedBy | None, Ending | None, Outcome | None]] = {
    "waiting": ("pending", None, None, Outcome("waiting")),
    "approved, under way": ("sending", "pressed", None, Outcome("working")),
    "went": ("sent", "pressed", None, Outcome("went")),
    "spoken, went": ("sent", "spoken", None, Outcome("went")),
    "failed": ("failed", "pressed", None, Outcome("failed")),
    "can't tell": ("unknown", "pressed", None, Outcome("cant_tell")),
    "the user's no": ("dismissed", "pressed", None, None),
    "typed no": ("dismissed", "typed", None, None),
    "withdrawn": ("dismissed", None, None, Outcome("withdrawn")),
    "expired after 30 minutes": (
        "dismissed",
        None,
        Expired(1800),
        Outcome("expired", Expired(1800)),
    ),
    "expired on the Mac": ("dismissed", None, Expired(600), Outcome("expired", Expired(600))),
    "expired, its wait not kept": (
        "dismissed",
        None,
        Expired(None),
        Outcome("expired", Expired(None)),
    ),
    "cancelled by a new message": (
        "dismissed",
        None,
        Cancelled(),
        Outcome("cancelled", Cancelled()),
    ),
    "superseded by a newer draft": (
        "dismissed",
        None,
        Superseded("card-2"),
        Outcome("superseded", Superseded("card-2")),
    ),
}


@pytest.mark.no_database
@pytest.mark.parametrize("state", STATES)
@pytest.mark.parametrize("kind", KINDS)
def test_every_kind_in_every_stored_state(kind: CardKind, state: str) -> None:
    status, by, ending, expected = STATES[state]
    no = Outcome("denied" if kind in HELD else "dismissed")

    assert card_outcome(_card(kind, status, by=by), ending) == (expected or no)


SAVING = {"saving_to_drafts": True}


@pytest.mark.no_database
@pytest.mark.parametrize(
    ("status", "outcome", "expected"),
    [
        ("sending", SAVING, Outcome("working", SavingToDrafts())),
        ("unknown", SAVING, Outcome("cant_tell", SavingToDrafts())),
        (
            "dismissed",
            {**SAVING, "saved_to_drafts": "draft-1", "mailbox": "Outlook"},
            Outcome("saved", SavedToDrafts("Outlook")),
        ),
    ],
)
def test_an_email_saved_to_drafts_is_a_save_never_a_send(
    status: CardStatus, outcome: dict[str, Any], expected: Outcome
) -> None:
    card = _card("email.send", status, by="pressed", outcome=outcome)

    assert card_outcome(card) == expected


def _made(database: Any, name: str) -> Card:
    return approvals.create_card(
        database,
        session_id="chat",
        tool_call_id=f"call-{name}",
        connection_id=None,
        account="Atlas",
        kind="auto_review.action",
        payload={"tool": "crm_change", "arguments": {}, "rule": "Update deals"},
        summary="Move the Acme pilot",
        now=1,
    )


def test_why_atlas_withdrew_a_card_is_read_from_what_was_kept() -> None:
    with closing(connect()) as database:
        sessions.create_session(database, "chat", source="chat", model="", now=1)
        expired, cancelled, again, denied, withdrawn, waiting = (
            _made(database, name)
            for name in ("expired", "cancelled", "again", "denied", "withdrawn", "waiting")
        )
        for card in (expired, cancelled, again, withdrawn):
            approvals.dismiss(database, card.id, now=2)
        approvals.dismiss(database, denied.id, now=2, by="pressed")
        card_expiries.record(database, expired.id, now=2, waited=1800)
        card_cancellations.record(database, cancelled.id, now=2)
        card_expiries.record(database, again.id, now=2, waited=600)
        card_cancellations.record(database, again.id, now=5)
        card_expiries.record(database, denied.id, now=2, waited=1800)
        made = (expired, cancelled, again, denied, withdrawn, waiting)
        found = [approvals.find_card(database, card.id) for card in made]

        kept = endings(database, [card for card in found if card is not None])

    assert kept == {expired.id: Expired(1800), cancelled.id: Cancelled(), again.id: Cancelled()}


@pytest.mark.parametrize("ended", ["expired", "cancelled"])
def test_a_card_brought_back_keeps_no_ending_so_withdrawn_again_it_reads_withdrawn(
    ended: str,
) -> None:
    with closing(connect()) as database:
        sessions.create_session(database, "chat", source="chat", model="", now=1)
        card = _made(database, ended)
        approvals.dismiss(database, card.id, now=2)
        if ended == "expired":
            card_expiries.record(database, card.id, now=2, waited=1800)
        else:
            card_cancellations.record(database, card.id, now=2)
        assert approvals.undismiss(database, card.id) is not None
        approvals.dismiss(database, card.id, now=3)
        found = approvals.find_card(database, card.id)
        assert found is not None

        kept = endings(database, [found])

    assert card_outcome(found, kept.get(found.id)) == Outcome("withdrawn")


def test_a_brought_back_saved_draft_card_dismissed_by_the_user_reads_dismissed() -> None:
    with closing(connect()) as database:
        sessions.create_session(database, "chat", source="chat", model="", now=1)
        card = approvals.create_card(
            database,
            session_id="chat",
            tool_call_id="call-email",
            connection_id=None,
            account="sam@acme.com",
            kind="email.send",
            payload={"to": ["priya@northwind.io"], "subject": "Q1 pricing", "body": "Thursday?"},
            summary="Email to priya@northwind.io: Q1 pricing",
            now=1,
        )
        claimed = email_draft_saves.claim(database, card, card.payload, now=2)
        assert claimed is not None
        email_draft_saves.saved(
            database,
            card.id,
            problem="Saved to your Gmail Drafts.",
            draft_id="draft-1",
            mailbox="Gmail",
            draft_version="v1",
        )
        brought_back = approvals.undismiss(database, card.id)
        assert brought_back is not None
        assert not (brought_back.outcome or {}).get("saving_to_drafts")
        dismissed = approvals.dismiss(database, card.id, now=3, by="pressed")
        assert dismissed is not None

    assert card_outcome(dismissed) == Outcome("dismissed")


def test_sending_a_brought_back_saved_draft_card_is_never_settled_as_a_draft_save() -> None:
    with closing(connect()) as database:
        sessions.create_session(database, "chat", source="chat", model="", now=1)
        card = approvals.create_card(
            database,
            session_id="chat",
            tool_call_id="call-email",
            connection_id=None,
            account="sam@acme.com",
            kind="email.send",
            payload={"to": ["priya@northwind.io"], "subject": "Q1 pricing", "body": "Thursday?"},
            summary="Email to priya@northwind.io: Q1 pricing",
            now=1,
        )
        claimed = email_draft_saves.claim(database, card, card.payload, now=2)
        assert claimed is not None
        email_draft_saves.saved(
            database,
            card.id,
            problem="Saved to your Gmail Drafts.",
            draft_id="draft-1",
            mailbox="Gmail",
            draft_version="v1",
        )
        brought_back = approvals.undismiss(database, card.id)
        assert brought_back is not None
        sending = approvals.start_sending(database, card.id, card.payload, now=3, by="pressed")
        assert sending is not None
        email_draft_saves.settle_interrupted(database)
        found = approvals.find_card(database, card.id)
        assert found is not None

    assert found.status == "sending"
    assert found.problem is None
    assert card_outcome(found) == Outcome("working")


def test_a_superseded_card_reads_superseded_from_its_stamped_outcome() -> None:
    with closing(connect()) as database:
        sessions.create_session(database, "chat", source="chat", model="", now=1)
        old = _made(database, "old")
        newer = _made(database, "newer")
        approvals.dismiss(
            database,
            old.id,
            now=2,
            problem=f"Superseded by a newer draft ({newer.id}).",
        )
        mark_superseded(database, old.id, newer.id)
        found = approvals.find_card(database, old.id)
        assert found is not None
        kept = endings(database, [found])

    assert kept == {old.id: Superseded(newer.id)}
    assert card_outcome(found) == Outcome("superseded", Superseded(newer.id))
    assert card_outcome(found, kept.get(found.id)) == Outcome("superseded", Superseded(newer.id))
