"""Canonical owned campaign receipts wake Atlas through current exact provider conversations."""

import json
import sqlite3
from dataclasses import asdict, replace
from email.utils import parseaddr
from typing import Any

from atlas.api import source_authority
from atlas.api.source_health import Health
from atlas.authority import AuthorityChanged
from atlas.connections import instantly_reads
from atlas.connections.reach import Reach
from atlas.integrations.errors import ProviderError
from atlas.store import campaign_providers, campaigns, connections, observations, source_positions
from atlas.store.db import transaction
from atlas.store.proactive_lifecycles import WAKE_UPS


def _owned(database: sqlite3.Connection, account: str, identifier: str) -> dict[str, Any] | None:
    row = database.execute(
        "SELECT campaign_id FROM campaign_events WHERE id=? AND connection_id=?",
        (identifier, account),
    ).fetchone()
    if not row:
        return None
    campaign = campaigns.find(database, row[0])
    binding = campaign_providers.find(database, row[0])
    if (
        not campaign
        or campaign.status == "stopped"
        or not binding
        or binding["connection_id"] != account
        or not binding["launch_operation_id"]
    ):
        return None
    event = next(
        (event for event in campaign_events(database, row[0]) if event["id"] == identifier), None
    )
    return {"campaign": campaign, "binding": binding, "event": event} if event else None


def campaign_events(database: sqlite3.Connection, campaign_id: str) -> list[dict[str, Any]]:
    from atlas.store.campaign_events import list_events

    return list_events(database, campaign_id, limit=100)


def collect(reach: Reach) -> None:
    if reach.connection.provider not in {"instantly", "smartlead"}:
        return
    database, account, now = reach.using.database, reach.connection, reach.now()
    rows = database.execute(
        "SELECT id FROM campaign_events WHERE connection_id=? AND kind!='sent' "
        "ORDER BY observed_at DESC,id LIMIT 100",
        (account.id,),
    ).fetchall()
    with transaction(database):
        for (identifier,) in rows:
            owned = _owned(database, account.id, identifier)
            if not owned:
                continue
            resource = "campaign.receipt:" + identifier
            key = "lifecycle:" + resource
            if source_positions.find(database, account.id, key):
                continue
            event = owned["event"]
            context: dict[str, object] = {
                "account_grants": observations.grants_of(account),
                "campaign_id": owned["campaign"].id,
                "campaign_revision": owned["campaign"].revision,
                "event": event,
                "transport": "canonical_owned_campaign_receipt",
            }
            observations.receive(
                database,
                observations.Observation(
                    "declared.changed",
                    account.id,
                    resource,
                    str(event["external_id"]) + ":" + str(event["kind"]),
                    now,
                    context,
                ),
                now,
            )
            source_positions.save(
                database,
                account.id,
                key,
                identifier,
                None,
                now,
                again_at=source_positions.UNTIL_WOKEN,
            )


async def current(reach: Reach, observation: observations.Observation) -> dict[str, object] | None:
    identifier = observation.resource.split(":", 1)[1]
    owned = _owned(reach.using.database, reach.connection.id, identifier)
    if not owned or not source_authority.permits(reach):
        return None
    campaign, binding, event = owned["campaign"], owned["binding"], owned["event"]
    if campaign.revision != observation.context.get("campaign_revision"):
        return None
    if reach.connection.provider != "instantly":
        raise ProviderError("not_allowed", "This provider conversation read is not installed.")
    reach = _scoped(reach, identifier, campaign.revision)
    actual = await instantly_reads.campaign(reach, binding["external_id"])
    if actual.summary.id != binding["external_id"]:
        raise ProviderError(
            "not_allowed", "The current campaign does not match its owned identity."
        )
    conversation = None
    if event["kind"] == "reply":
        cursor = None
        for _ in range(10):
            page = await instantly_reads.replies(
                reach,
                campaign_id=binding["external_id"],
                lead=event["email"],
                unread=False,
                after=None,
                before=None,
                most=100,
                cursor=cursor,
            )
            conversation = next(
                (reply for reply in page.replies if reply.id == event["external_id"]), None
            )
            if conversation or not page.cursor or page.cursor == cursor:
                break
            cursor = page.cursor
        if (
            not conversation
            or conversation.campaign_id != binding["external_id"]
            or conversation.lead.casefold() != event["email"].casefold()
            or parseaddr(conversation.to)[1].casefold()
            not in campaign_providers.historical_accounts(reach.using.database, campaign.id)
        ):
            raise ProviderError("not_found", "The exact current reply is outside the bounded read.")
    latest = _owned(reach.using.database, reach.connection.id, identifier)
    if (
        not latest
        or latest["campaign"].revision != campaign.revision
        or not source_authority.permits(reach)
    ):
        return None
    return {
        "campaign_id": campaign.id,
        "campaign_revision": campaign.revision,
        "current_conversation": json.loads(json.dumps(asdict(conversation), default=str))
        if conversation
        else None,
        "current_campaign": json.loads(json.dumps(asdict(actual), default=str)),
        "current_plan": asdict(campaign.plan),
        "owned_receipt": event,
        "complete_history": False,
        "instruction": (
            "Sending and sequence completion are stages, not proof all expected outcomes finished. "
            "Preserve actual expected replies only. Respect current audience, sender, exclusions, "
            "revision and Stop; a new reply grants no further sends or paid outreach. Missing "
            "current delivery evidence cannot prove delivery. Canonical receipts are reused; "
            "no second campaign engine or provider callback registration is installed."
        ),
    }


def health(database: sqlite3.Connection, account: connections.Connection) -> Health | None:
    if account.provider not in {"instantly", "smartlead"}:
        return None
    row = database.execute(
        "SELECT max(last_observed_at) FROM source_positions WHERE connection_id=? "
        "AND product LIKE 'lifecycle:campaign.receipt:%'",
        (account.id,),
    ).fetchone()
    if not row or row[0] is None:
        return None
    retained = database.execute(
        "SELECT id FROM campaign_events WHERE connection_id=? AND kind!='sent' "
        "ORDER BY observed_at DESC,id LIMIT 100",
        (account.id,),
    ).fetchall()
    if not any(_owned(database, account.id, item[0]) for item in retained):
        return None
    pending = database.execute(
        "SELECT count(*) FROM proactive_observations WHERE connection_id=? "
        f"AND source='declared.changed' AND stage IN {WAKE_UPS.sql('unadmitted')}",
        (account.id,),
    ).fetchone()[0]
    return Health(
        "monitoring",
        "Owned canonical campaign receipts are observed after existing reconciliation; "
        "current exact conversations are reread. No native push or second campaign poller "
        "is installed; only the latest 100 retained receipts are covered.",
        row[0],
        pending,
    )


def _scoped(reach: Reach, identifier: str, revision: int) -> Reach:
    previous = reach.using.before_request

    def check() -> None:
        if previous:
            previous()
        owned = _owned(reach.using.database, reach.connection.id, identifier)
        if not owned or owned["campaign"].revision != revision:
            raise AuthorityChanged("The owned campaign stopped or changed revision.")

    return replace(reach, using=replace(reach.using, before_request=check))
