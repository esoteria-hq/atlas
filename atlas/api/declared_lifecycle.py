"""Existing Link receipts produce observations without another purchase poller or credentials."""

import sqlite3

from atlas.api import business_observers, campaign_observation_context, source_authority
from atlas.api.source_health import Health
from atlas.connections.reach import Reach, Using
from atlas.store import connections, observations, source_positions
from atlas.store.db import transaction
from atlas.store.proactive_lifecycles import WAKE_UPS


def _link(
    database: sqlite3.Connection, connection_id: str, card_id: str
) -> dict[str, object] | None:
    row = database.execute(
        "SELECT id,summary,status,problem,result_id,decided_at,"
        "json_extract(payload,'$.link_status') FROM approvals WHERE id=? AND connection_id=? "
        "AND kind='finance.buy' AND json_extract(payload,'$.provider')='link'",
        (card_id, connection_id),
    ).fetchone()
    if not row:
        return None
    return {
        "purchase_card_id": row[0],
        "summary": row[1],
        "status": row[2],
        "problem": row[3],
        "receipt_id": row[4],
        "decision_at": row[5],
        "link_status": row[6],
        "complete_history": False,
        "instruction": (
            "This is current retained evidence from the existing Link purchase job. "
            "Never repeat the purchase or expose payment credentials. Authorized, paid and "
            "delivered are different stages; unknown checkout outcomes do not prove fulfilment."
        ),
    }


def collect(reach: Reach) -> None:
    if source_authority.permits(reach):
        campaign_observation_context.collect(reach)
    if reach.connection.provider != "link" or not source_authority.permits(reach):
        return
    database, account, now = reach.using.database, reach.connection, reach.now()
    rows = database.execute(
        "SELECT id FROM approvals WHERE connection_id=? "
        "AND kind='finance.buy' AND json_extract(payload,'$.provider')='link' "
        "ORDER BY created_at DESC LIMIT 100",
        (account.id,),
    ).fetchall()
    for (card_id,) in rows:
        current = _link(database, account.id, card_id)
        if current is None:
            continue
        key = "lifecycle:link.purchase:" + card_id
        previous = source_positions.find(database, account.id, key)
        digest = business_observers.fingerprint(current)
        if previous and previous.marker == digest:
            continue
        with transaction(database):
            if previous and previous.marker and previous.marker != digest:
                context: dict[str, object] = {
                    **current,
                    "account_grants": observations.grants_of(account),
                }
                observations.receive(
                    database,
                    observations.Observation(
                        "declared.changed",
                        account.id,
                        "link.purchase:" + card_id,
                        digest,
                        now,
                        context,
                    ),
                    now,
                )
            source_positions.save(
                database, account.id, key, digest, None, now, again_at=source_positions.UNTIL_WOKEN
            )


def current(using: Using, observation: observations.Observation) -> dict[str, object] | None:
    if not source_authority.admitted(using.database, observation):
        return None
    kind, card_id = observation.resource.split(":", 1)
    return (
        _link(using.database, observation.connection_id, card_id)
        if kind == "link.purchase"
        else None
    )


def health(database: sqlite3.Connection, account: connections.Connection) -> Health | None:
    campaign = campaign_observation_context.health(database, account)
    if campaign:
        return campaign
    if account.provider != "link":
        return None
    rows = database.execute(
        "SELECT last_observed_at FROM source_positions WHERE connection_id=? "
        "AND product LIKE 'lifecycle:link.purchase:%'",
        (account.id,),
    ).fetchall()
    if not rows:
        return None
    observed = max((r[0] for r in rows if r[0] is not None), default=None)
    pending = database.execute(
        "SELECT count(*) FROM proactive_observations WHERE connection_id=? "
        f"AND source='declared.changed' AND stage IN {WAKE_UPS.sql('unadmitted')}",
        (account.id,),
    ).fetchone()[0]
    return Health(
        "monitoring",
        (
            "Existing owned Link purchase lifecycle receipts are observed; payment credentials "
            "never enter event context and no second purchase poller runs."
        ),
        observed,
        pending,
    )
