"""Save an email card's reviewed snapshot once; uncertain mailbox saves never become sends."""

from collections.abc import Mapping
from dataclasses import replace
from typing import Any

import httpx

from atlas.approvals import card_summaries
from atlas.approvals.approval_authority import (
    CardRefused,
    already_decided,
    check_revision,
    waiting_card,
)
from atlas.approvals.carrying import edited, outgoing
from atlas.connections import mail
from atlas.connections.reach import Using, reach_bound
from atlas.integrations.errors import AuthorityChanged, ProviderError, may_have_done
from atlas.integrations.mail_types import DraftChanged, DraftInMail
from atlas.store import action_reviews, email_draft_saves, saved_drafts
from atlas.store.approvals import Card
from atlas.store.connections import PROVIDER_NAMES

_MAILBOXES = {"google": "Gmail", "microsoft": "Outlook"}


def mailbox_name(provider: str) -> str | None:
    """The mailbox name shown to the user for `provider` ("Gmail", "Outlook"), or None."""
    return _MAILBOXES.get(provider)


def _card_draft(card: Card) -> DraftInMail | None:
    outcome = card.outcome or {}
    draft_id = outcome.get("saved_to_drafts")
    if not isinstance(draft_id, str) or not draft_id:
        return None
    version = outcome.get("draft_version")
    return DraftInMail(draft_id, version if isinstance(version, str) and version else None)


async def save(
    card_id: str,
    using: Using,
    *,
    now: float,
    edits: Mapping[str, Any],
    expected_revision: int | None,
) -> Card:
    """Claim the reviewed email before awaiting; known refusals reopen it, uncertain saves don't.
    Raises CardRefused before a claim when the card or its authority no longer matches."""
    card = waiting_card(using.database, card_id)
    check_revision(card, expected_revision)
    if card.kind != "email.send":
        raise CardRefused("Only an email can be saved to Drafts.")
    try:
        action_reviews.check(using.database, card.id, now=now)
    except AuthorityChanged as error:
        raise CardRefused(str(error)) from error
    using = replace(
        using,
        before_request=lambda: action_reviews.check(
            using.database, card.id, now=using.clock().timestamp()
        ),
    )
    reach = reach_bound(using, card.connection_id) if card.connection_id else None
    if reach is None:
        raise CardRefused("This mailbox is no longer connected.")
    card_prior = _card_draft(card)
    prior_pair = (card_prior.draft_id, card_prior.version) if card_prior is not None else None
    payload = edited(card, edits)
    claimed = email_draft_saves.claim(
        using.database, card, payload, now=now, summary=card_summaries.following(card, payload)
    )
    if claimed is None:
        raise already_decided(using.database, card.id)
    dispatched = False
    try:
        email = await outgoing(claimed, reach)
        earlier = card_prior
        if earlier is None:
            kept = (
                saved_drafts.on_thread(using.database, reach.connection.id, email.thread_id)
                if email.thread_id
                else saved_drafts.matching(
                    using.database,
                    session_id=card.session_id,
                    connection_id=reach.connection.id,
                    recipients=[*email.to, *email.cc, *email.bcc],
                    subject=email.subject,
                )
            )
            if kept is not None:
                earlier = DraftInMail(*kept)
        dispatched = True
        draft = await mail.save_draft(reach, email, replacing=earlier)
    except DraftChanged:
        return email_draft_saves.finish(
            using.database,
            card.id,
            "pending",
            problem=(
                "Nothing was saved: you changed the draft Atlas saved earlier, so it stays as"
                " you left it."
            ),
            prior_draft=prior_pair,
        )
    except ProviderError as error:
        unknown = dispatched and may_have_done(error)
        return email_draft_saves.finish(
            using.database,
            card.id,
            "unknown" if unknown else "pending",
            problem=email_draft_saves.UNKNOWN if unknown else f"It couldn't be saved: {error}",
            prior_draft=None if unknown else prior_pair,
        )
    except AuthorityChanged as error:
        return email_draft_saves.finish(
            using.database,
            card.id,
            "pending",
            problem=f"It couldn't be saved: {error}",
            prior_draft=prior_pair,
        )
    except httpx.HTTPError:
        return email_draft_saves.finish(
            using.database,
            card.id,
            "unknown" if dispatched else "pending",
            problem=email_draft_saves.UNKNOWN if dispatched else "The mailbox couldn't be reached.",
            prior_draft=None if dispatched else prior_pair,
        )
    except BaseException:
        email_draft_saves.finish(
            using.database,
            card.id,
            "unknown" if dispatched else "pending",
            problem=email_draft_saves.UNKNOWN
            if dispatched
            else "The save stopped before reaching the mailbox.",
            prior_draft=None if dispatched else prior_pair,
        )
        raise
    saved_drafts.keep(
        using.database,
        session_id=card.session_id,
        account=reach.account,
        recipients=[*email.to, *email.cc, *email.bcc],
        subject=email.subject,
        now=now,
        connection_id=reach.connection.id,
        thread_id=email.thread_id,
        draft_id=draft.draft_id,
        draft_version=draft.version,
    )
    provider = reach.connection.provider
    mailbox = mailbox_name(provider) or PROVIDER_NAMES.get(provider, provider)
    return email_draft_saves.saved(
        using.database,
        card.id,
        problem=f"Saved to your {mailbox} Drafts.",
        draft_id=draft.draft_id,
        mailbox=mailbox,
        draft_version=draft.version,
    )
