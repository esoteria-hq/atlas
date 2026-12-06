"""Launch cards (`instantly.send` on the wire): an Atlas campaign in Instantly starting to send
(`launch`), or people added to one that is sending (`add_people`); nothing changes in Instantly
before Approve (docs/adr/2026-10-09-proposing-never-blocks-a-run.md)."""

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
    status: Literal["sent", "failed", "unknown"]
    outcome: JsonObject | None = None
    problem: str | None = None


async def launching(
    reach: Reach, database: sqlite3.Connection, campaign_id: str, found: Campaign
) -> JsonObject:
    """The `launch` payload for the campaign as `found` now, with anyone in it the user left out.
    Raises ProviderError, httpx errors."""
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
    campaign = payload["campaign"]
    if payload["action"] == "launch":
        return f"Launch “{campaign}” in {payload['workspace']}"
    return f"Add {_people(int(payload['people']))} to “{campaign}”, which is sending"


async def execute(card: Card, reach: Reach, database: sqlite3.Connection) -> Sent:
    """Do what the approved card says. Never raises for Instantly's sake. In the user's
    Atlas-supplied workspace, what it says never names the supplier."""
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
    emails: list[dict[str, Any]] = [
        {
            "variants": [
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
        # Instantly holds people added to a paused campaign, and never emails a finished one's.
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
