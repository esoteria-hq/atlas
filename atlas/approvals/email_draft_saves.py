"""Save an email card's reviewed snapshot once; uncertain mailbox saves never become sends."""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import replace
from typing import Any

import httpx

from atlas.approvals import card_summaries
from atlas.connections import mail
from atlas.connections.reach import Reach, Using, reach_bound
from atlas.integrations.errors import AuthorityChanged, ProviderError, may_have_done
from atlas.integrations.mail_types import Outgoing
from atlas.store import action_reviews, email_draft_saves
from atlas.store.approvals import Card
from atlas.store.connections import PROVIDER_NAMES

# The mailbox a provider's account keeps its Drafts in, as the user knows it.
_MAILBOXES = {"google": "Gmail", "microsoft": "Outlook"}


async def save(
    card_id: str,
    using: Using,
    outgoing: Callable[[Card, Reach], Awaitable[Outgoing]],
    *,
    now: float,
    edits: Mapping[str, Any],
    expected_revision: int | None,
) -> Card:
    """Claim the reviewed email before awaiting; known refusals reopen it, uncertain saves don't.
    Raises CardRefused before a claim when the card or its authority no longer matches."""
    from atlas.approvals import approvals

    card = approvals.waiting_card(using.database, card_id)
    approvals.check_revision(card, expected_revision)
    if card.kind != "email.send":
        raise approvals.CardRefused("Only an email can be saved to Drafts.")
    try:
        action_reviews.check(using.database, card.id, now=now)
    except AuthorityChanged as error:
        raise approvals.CardRefused(str(error)) from error
    using = replace(
        using,
        before_request=lambda: action_reviews.check(
            using.database, card.id, now=using.clock().timestamp()
        ),
    )
    reach = reach_bound(using, card.connection_id) if card.connection_id else None
    if reach is None:
        raise approvals.CardRefused("This mailbox is no longer connected.")
    payload = approvals.edited(card, edits)
    claimed = email_draft_saves.claim(
        using.database, card, payload, now=now, summary=card_summaries.following(card, payload)
    )
    if claimed is None:
        raise approvals.already_decided(using.database, card.id)
    dispatched = False
    try:
        email = await outgoing(claimed, reach)
        dispatched = True
        draft = await mail.save_draft(reach, email)
    except ProviderError as error:
        unknown = dispatched and may_have_done(error)
        return email_draft_saves.finish(
            using.database,
            card.id,
            "unknown" if unknown else "pending",
            problem=email_draft_saves.UNKNOWN if unknown else f"It couldn't be saved: {error}",
        )
    except AuthorityChanged as error:
        return email_draft_saves.finish(
            using.database, card.id, "pending", problem=f"It couldn't be saved: {error}"
        )
    except httpx.HTTPError:
        return email_draft_saves.finish(
            using.database,
            card.id,
            "unknown" if dispatched else "pending",
            problem=email_draft_saves.UNKNOWN if dispatched else "The mailbox couldn't be reached.",
        )
    except BaseException:
        email_draft_saves.finish(
            using.database,
            card.id,
            "unknown" if dispatched else "pending",
            problem=email_draft_saves.UNKNOWN
            if dispatched
            else "The save stopped before reaching the mailbox.",
        )
        raise
    provider = reach.connection.provider
    mailbox = _MAILBOXES.get(provider) or PROVIDER_NAMES.get(provider, provider)
    return email_draft_saves.finish(
        using.database,
        card.id,
        "dismissed",
        problem=approvals.saved_to_drafts(mailbox),
        draft_id=draft.draft_id,
        mailbox=mailbox,
    )
