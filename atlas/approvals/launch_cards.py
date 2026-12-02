"""Launch cards (`instantly.send` on the wire): an Atlas campaign in Instantly starting to send
(`launch`), or people added to one that is sending (`add_people`), who get its emails at once;
nothing changes in Instantly before Approve (docs/adr/2026-10-09-proposing-never-blocks-a-run.md).
The payload holds what the card shows (the workspace, the campaign and its status when proposed, how
many people, every variant of every email of its sequence with each link's address after its
words, who each email is copied to, sending accounts, schedule, daily limit and stop-on-reply, and
who in it the rep left out) and, to add people, the exact `/leads/add` body. Nothing on the card
can be edited: what it sends is changed by asking Atlas again.

A card sends exactly what it shows. While a launch card waits, `waiting_launch` names it so
Atlas's own edits and lead adds to that campaign are refused. At Approve the campaign is read
again: anything the card shows that changed meanwhile (`as_proposed` records it, the emails' HTML
among it, and for a launch who is in it) fails the card without sending; so does, for a launch,
anyone in it the rep left out.

Executing one never calls the model and never retries. A launch activates the campaign, then
reads it back for the outcome ("Sending: …", or the status Instantly gives). Adding people drops
anyone the rep left out since the card was proposed and always skips anyone already in the
workspace. Instantly refusing fails the card in its words; a request cut off, or Instantly failing
on its side (a 5xx), ends it `unknown`, since Instantly may have started sending. A card in the
rep's Atlas-supplied workspace says all this without the supplier's name
(`atlas.supplier_words`).
"""

import hashlib
import json
import logging
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal, cast

import httpx

from atlas.connections import instantly_reads
from atlas.connections.instantly_drafts import WHY_NOT_ADDED, Added, campaign_status, count_added
from atlas.connections.instantly_leads import campaign_leads, without_left_out
from atlas.connections.instantly_reads import ACTIVE, Campaign, status_words
from atlas.connections.reach import Reach
from atlas.integrations.errors import ProviderError, may_have_done
from atlas.integrations.mail_text import html_to_text
from atlas.store.approvals import Card, JsonObject, waiting_cards
from atlas.supplier_words import unnamed

logger = logging.getLogger(__name__)

UNKNOWN_SEND = (
    "Atlas can't tell whether Instantly started sending: check the campaign in Instantly before"
    " asking again."
)


@dataclass(frozen=True)
class Sent:
    """How a send ended, why when it didn't, and what Instantly says now (`outcome`: `said`)."""

    status: Literal["sent", "failed", "unknown"]
    outcome: JsonObject | None = None
    problem: str | None = None


async def launching(
    reach: Reach, database: sqlite3.Connection, campaign_id: str, found: Campaign
) -> JsonObject:
    """The `launch` payload for the campaign as `found` now, with anyone in it the rep left out
    (read from Instantly now). Raises ProviderError, httpx errors."""
    leads = await campaign_leads(reach, campaign_id)
    _, left_out = without_left_out(database, leads)
    return _shown(reach, campaign_id, found) | {
        "action": "launch",
        "people": found.summary.numbers.leads,
        "left_out": left_out,
        "as_proposed": _as_proposed(found, leads),
    }


def adding(
    reach: Reach, campaign_id: str, found: Campaign, body: JsonObject, left_out: list[str]
) -> JsonObject:
    """The `add_people` payload: `body` (its leads, without anyone the rep left out: their emails
    are `left_out`) going to the campaign as `found` now, with a fingerprint of its sequence and
    settings (not who is in it: people are being added)."""
    leads = cast(list[JsonObject], body["leads"])
    return _shown(reach, campaign_id, found) | {
        "action": "add_people",
        "people": len(leads),
        "left_out": left_out,
        "body": body | {"skip_if_in_workspace": True},
        "as_proposed": _as_proposed(found, None),
    }


def adding_emails(payload: JsonObject) -> list[str]:
    """The emails of the people an `add_people` card adds; empty for a launch."""
    leads = cast(list[JsonObject], payload.get("body", {}).get("leads", []))
    return [str(lead.get("email") or "") for lead in leads]


def waiting_launch(
    database: sqlite3.Connection, connection_id: str, campaign_id: str
) -> Card | None:
    """The launch card waiting for the rep's decision on the campaign, if there is one."""
    return next(
        (
            card
            for card in waiting_cards(database)
            if card.kind == "instantly.send"
            and card.connection_id == connection_id
            and card.payload.get("action") == "launch"
            and card.payload.get("campaign_id") == campaign_id
        ),
        None,
    )


def summary(payload: JsonObject) -> str:
    """The card's one line."""
    campaign = payload["campaign"]
    if payload["action"] == "launch":
        return f"Launch “{campaign}” in {payload['workspace']}"
    return f"Add {_people(int(payload['people']))} to “{campaign}”, which is sending"


async def execute(card: Card, reach: Reach, database: sqlite3.Connection) -> Sent:
    """Do what the approved card says, through `reach`. Never raises for Instantly's sake. In the
    rep's Atlas-supplied workspace, what it says never names the supplier."""
    sent = await _executed(card, reach, database)
    if not reach.connection.atlas_supplied:
        return sent
    said = (sent.outcome or {}).get("said")
    return Sent(
        sent.status,
        {**sent.outcome, "said": unnamed(said)} if sent.outcome and isinstance(said, str) else None,
        unnamed(sent.problem) if sent.problem else None,
    )


async def _executed(card: Card, reach: Reach, database: sqlite3.Connection) -> Sent:
    try:
        if card.payload["action"] == "launch":
            return await _launch(card.payload, reach, database)
        return await _add_people(card.payload, reach, database)
    except ProviderError as error:
        if may_have_done(error):
            logger.warning("Instantly failed on its side during an instantly.send card")
            return Sent("unknown", problem=UNKNOWN_SEND)
        return Sent("failed", problem=f"{error} Nothing was sent.")
    except httpx.HTTPError as error:
        logger.warning("an instantly.send card was cut off: %s", type(error).__name__)
        return Sent("unknown", problem=UNKNOWN_SEND)


async def _launch(payload: JsonObject, reach: Reach, database: sqlite3.Connection) -> Sent:
    campaign_id = str(payload["campaign_id"])
    if (stopped := await _still_as_shown(payload, reach, database)) is not None:
        return stopped
    await reach.instantly().request(reach, "POST", f"/campaigns/{campaign_id}/activate")
    try:
        name, status = await campaign_status(reach, campaign_id)
    except (ProviderError, httpx.HTTPError):
        return Sent(
            "sent",
            {
                "said": "Instantly took the launch, but Atlas couldn't read the campaign back:"
                " check it in Instantly."
            },
        )
    if status == ACTIVE:
        return Sent("sent", {"said": f"Sending: “{name}” is active."})
    words = status_words(status)
    return Sent("sent", {"said": f"Instantly took the launch, but says “{name}” is {words}."})


async def _still_as_shown(
    payload: JsonObject, reach: Reach, database: sqlite3.Connection
) -> Sent | None:
    """Why the card can't go ahead as it shows the campaign, read from Instantly now: something
    the card shows changed, or (for a launch) someone in it the rep left out. None when it is as
    shown."""
    campaign_id = str(payload["campaign_id"])
    launch = payload["action"] == "launch"
    try:
        found = await instantly_reads.campaign(reach, campaign_id)
        leads = await campaign_leads(reach, campaign_id) if launch else None
    except (ProviderError, httpx.HTTPError) as error:
        said = str(error) if isinstance(error, ProviderError) else "Instantly didn't answer."
        doing = "launching it" if launch else "adding people to it"
        return Sent(
            "failed",
            problem=f"Atlas couldn't read the campaign again before {doing}: {said}"
            " Nothing was sent.",
        )
    _, left_out = without_left_out(database, leads or [])
    if left_out:
        who = ", ".join(left_out)
        verb = "is" if len(left_out) == 1 else "are"
        if reach.connection.atlas_supplied:
            # The rep can't reach the workspace Atlas keeps for their Atlas mailboxes.
            return Sent(
                "failed",
                problem=f"{who} {verb} in the campaign, but you left them out: nothing went.",
            )
        return Sent(
            "failed",
            problem=f"{who} {verb} in the campaign, but you left them out: remove them from it in"
            " Instantly (Atlas can't remove leads), then ask Atlas for a new card. Nothing was"
            " sent.",
        )
    # A card proposed before cards kept a fingerprint can't show nothing changed, so it stops.
    proposed = cast(dict[str, str], payload.get("as_proposed", {}))
    now = _as_proposed(found, leads)
    changed = [what for what, part in now.items() if proposed.get(what) != part]
    if changed:
        return Sent(
            "failed",
            problem=f"The campaign changed after the card was made: {', '.join(changed)}."
            " Nothing was sent.",
        )
    return None


async def _add_people(payload: JsonObject, reach: Reach, database: sqlite3.Connection) -> Sent:
    body = cast(JsonObject, payload["body"])
    leads = cast(list[JsonObject], body["leads"])
    keeping, dropped = without_left_out(database, leads)
    if not keeping:
        return Sent(
            "failed", problem="Everyone it would add was left out since, so nothing was sent."
        )
    if (stopped := await _still_as_shown(payload, reach, database)) is not None:
        return stopped
    sending = body | {"leads": keeping, "skip_if_in_workspace": True}
    answer = await reach.instantly().request(reach, "POST", "/leads/add", body=sending)
    added = Added()
    count_added(added, answer, 0, len(keeping))
    said = f"Added {_people(added.added)} to “{payload['campaign']}”."
    skipped = [f"{n:,} {WHY_NOT_ADDED[why]}" for why, n in added.not_added.items() if n]
    if dropped:
        skipped.append(f"{len(dropped):,} you left out since")
    if skipped:
        said += f" Not added: {'; '.join(skipped)}."
    return Sent("sent", {"said": said})


def _shown(reach: Reach, campaign_id: str, found: Campaign) -> JsonObject:
    """What every instantly.send card shows of the campaign."""
    emails: list[dict[str, Any]] = [
        {
            "variants": [
                # The words with every link's address, so the rep sees where each one goes.
                {
                    "subject": variant.subject,
                    "text": html_to_text(variant.html, link_addresses=True),
                }
                for variant in step.variants
            ],
            "then_wait_days": step.wait_days,
        }
        for step in found.steps
    ]
    dates = [("From", found.start_date), ("Until", found.end_date)]
    return {
        "campaign_id": campaign_id,
        "workspace": reach.connection.name,
        # Sent from the rep's Atlas mailboxes, in the workspace Atlas keeps for them.
        "atlas_mailboxes": reach.connection.atlas_supplied,
        "campaign": found.summary.name,
        "status": found.summary.status,
        "emails": emails,
        "cc": list(found.cc),
        "bcc": list(found.bcc),
        "sending_accounts": list(found.accounts),
        "schedule": [*found.schedule, *(f"{word} {day}" for word, day in dates if day)],
        "daily_limit": found.daily_limit,
        "stop_on_reply": found.stop_on_reply,
        "left_out": [],
    }


def _as_proposed(found: Campaign, leads: Sequence[JsonObject] | None) -> dict[str, str]:
    """A fingerprint of each thing a card shows of the campaign, by how the rep would name a
    change to it: the emails as Instantly sends them (their HTML, not only the words shown), and,
    given `leads` (a launch), who is in it (how many, and their emails, so a swap shows too)."""
    parts: dict[str, object] = {
        "its emails": [
            [step.wait_days, [[variant.subject, variant.html] for variant in step.variants]]
            for step in found.steps
        ],
        "its sending accounts": found.accounts,
        "who is copied": [found.cc, found.bcc],
        "when it sends": [found.schedule, found.start_date, found.end_date],
        "its daily limit": found.daily_limit,
        "stopping on a reply": found.stop_on_reply,
        # Paused or finished since the card, people added would wait, or never be emailed.
        "whether it's sending": found.summary.status,
    }
    if leads is not None:
        emails = sorted(str(lead.get("email") or "").strip().lower() for lead in leads)
        parts["who is in it"] = [found.summary.numbers.leads, emails]
        parts["personalized content"] = sorted(
            (str(lead.get("email", "")).casefold(), lead.get("custom_variables", {}))
            for lead in leads
        )
    return {
        what: hashlib.sha256(json.dumps(part, sort_keys=True).encode()).hexdigest()
        for what, part in parts.items()
    }


def _people(count: int) -> str:
    return "1 person" if count == 1 else f"{count:,} people"
