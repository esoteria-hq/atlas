"""Save an email card's reviewed snapshot once; uncertain mailbox saves never become sends."""

import sqlite3
from collections.abc import Mapping
from dataclasses import replace
from typing import Any

import httpx

from atlas.approvals import card_summaries
from atlas.approvals.approval_authority import (
    CardRefused,
    already_decided,
    check_revision,
    target_card,
    waiting_card,
)
from atlas.approvals.carrying import edited, outgoing
from atlas.connections import mail
from atlas.connections.reach import Reach, Using, reach_bound
from atlas.integrations.errors import AuthorityChanged, ProviderError, may_have_done
from atlas.integrations.mail_types import DraftChanged, DraftInMail, Outgoing
from atlas.store import action_permissions, action_reviews, email_draft_saves, saved_drafts
from atlas.store.approvals import Card
from atlas.store.connections import PROVIDER_NAMES

_MAILBOXES = {"google": "Gmail", "microsoft": "Outlook"}


def mailbox_name(provider: str) -> str | None:
    return _MAILBOXES.get(provider)


def _card_draft(card: Card) -> DraftInMail | None:
    outcome = card.outcome or {}
    draft_id = outcome.get("saved_to_drafts")
    if not isinstance(draft_id, str) or not draft_id:
        return None
    version = outcome.get("draft_version")
    return DraftInMail(draft_id, version if isinstance(version, str) and version else None)


def _earlier(
    database: sqlite3.Connection,
    card: Card,
    card_prior: DraftInMail | None,
    connection_id: str,
    email: Outgoing,
) -> DraftInMail | None:
    if email.thread_id:
        kept = saved_drafts.on_thread(database, connection_id, email.thread_id)
        return DraftInMail(*kept) if kept is not None else card_prior
    kept = saved_drafts.matching(
        database,
        session_id=card.session_id,
        connection_id=connection_id,
        recipients=[*email.to, *email.cc, *email.bcc],
        subject=email.subject,
    )
    if kept is not None:
        return DraftInMail(*kept)
    if card_prior is not None:
        by_id = saved_drafts.by_draft_id(database, connection_id, card_prior.draft_id)
        return DraftInMail(*by_id) if by_id is not None else card_prior
    return None


async def _write_draft(
    claimed: Card,
    reach: Reach,
    using: Using,
    card_prior: DraftInMail | None,
    *,
    now: float,
) -> Card:
    prior_pair = (card_prior.draft_id, card_prior.version) if card_prior is not None else None
    dispatched = False
    try:
        email = await outgoing(claimed, reach)
        earlier = _earlier(using.database, claimed, card_prior, reach.connection.id, email)
        dispatched = True
        draft = await mail.save_draft(reach, email, replacing=earlier)
    except DraftChanged:
        return email_draft_saves.finish(
            using.database,
            claimed.id,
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
            claimed.id,
            "unknown" if unknown else "pending",
            problem=email_draft_saves.UNKNOWN if unknown else f"It couldn't be saved: {error}",
            prior_draft=None if unknown else prior_pair,
        )
    except AuthorityChanged as error:
        return email_draft_saves.finish(
            using.database,
            claimed.id,
            "pending",
            problem=f"It couldn't be saved: {error}",
            prior_draft=prior_pair,
        )
    except httpx.HTTPError:
        return email_draft_saves.finish(
            using.database,
            claimed.id,
            "unknown" if dispatched else "pending",
            problem=email_draft_saves.UNKNOWN if dispatched else "The mailbox couldn't be reached.",
            prior_draft=None if dispatched else prior_pair,
        )
    except BaseException:
        email_draft_saves.finish(
            using.database,
            claimed.id,
            "unknown" if dispatched else "pending",
            problem=email_draft_saves.UNKNOWN
            if dispatched
            else "The save stopped before reaching the mailbox.",
            prior_draft=None if dispatched else prior_pair,
        )
        raise
    saved_drafts.keep(
        using.database,
        session_id=claimed.session_id,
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
        claimed.id,
        problem=f"Saved to your {mailbox} Drafts.",
        draft_id=draft.draft_id,
        mailbox=mailbox,
        draft_version=draft.version,
    )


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
    payload = edited(card, edits)
    effective = target_card(card, payload)
    switched = effective.connection_id != card.connection_id
    if switched:
        try:
            action_permissions.check(using.database, effective)
        except AuthorityChanged as error:
            raise CardRefused(str(error)) from error
    reach = reach_bound(using, effective.connection_id) if effective.connection_id else None
    if reach is None:
        raise CardRefused("This mailbox is no longer connected.")
    card_prior = None if switched else _card_draft(card)
    claimed = email_draft_saves.claim(
        using.database,
        card,
        payload,
        now=now,
        target=email_draft_saves.ClaimTarget(
            summary=card_summaries.following(card, payload),
            connection_id=effective.connection_id if switched else None,
            account=effective.account if switched else None,
        ),
    )
    if claimed is None:
        raise already_decided(using.database, card.id)
    return await _write_draft(claimed, reach, using, card_prior, now=now)
