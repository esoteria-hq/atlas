"""An approved `crm.change` card made: the change written once through the CRM's translator and the
record read back, then the Rolodex page kept in step with what the CRM says now."""

import datetime
import logging
import sqlite3
from decimal import Decimal, InvalidOperation
from typing import Any

from atlas import config
from atlas.connections import crm_changes
from atlas.connections.reach import Reach
from atlas.integrations.crm_types import CrmDeal, CrmEditable
from atlas.integrations.errors import ProviderError
from atlas.store.approvals import Card, JsonObject
from atlas.store.connections import PROVIDER_NAMES, Connection
from atlas.store.rolodex_pages import Refused
from atlas.store.rolodex_people import crm_account, deal_by_key, link_crm, update_deal

logger = logging.getLogger(__name__)

_LADDER = ("contacted", "replied", "meeting", "negotiating")
_CLOSED = ("won", "lost")


class Unconfirmed(Exception):
    """The CRM took the change, but Atlas couldn't read the record back to confirm it; the
    message says so, for the user."""


async def make(
    card: Card, reach: Reach, database: sqlite3.Connection, *, now: float
) -> tuple[str, str]:
    """Make the card's change and keep its Rolodex page in step; the record's CRM id, and why its
    note wasn't added ("" otherwise). Raises ProviderError (refused, or done otherwise than
    asked), Unconfirmed, and httpx errors when the CRM stops answering mid-way."""
    payload = card.payload
    crm, word, name = str(payload["crm"]), str(payload["word"]), str(payload["name"])
    changed = await crm_changes.change(reach, payload)
    if changed.now is None:
        raise Unconfirmed(
            f"{crm} took the change, but Atlas couldn't read the {word} back to confirm it: check"
            f" {name} in {crm}. {changed.note_problem}".strip()
        )
    try:
        _keep_page(
            payload,
            reach.connection,
            changed.now,
            datetime.datetime.fromtimestamp(now, config.rep_timezone() or datetime.UTC).date(),
        )
    except Refused:
        logger.warning("crm.change %s: its Rolodex page wasn't kept in step", card.id)
    if changed.differs:
        held = "; ".join(
            f"{crm_changes.LABELS[field].lower()} {value or 'empty'}, not {payload[field]}"
            for field, value in changed.differs
        )
        raise ProviderError("failed", f"{crm} took the change, but {name} now has {held}.")
    return str(payload["crm_id"]), changed.note_problem


def _keep_page(
    payload: JsonObject, connection: Connection, record: CrmEditable, today: datetime.date
) -> None:
    found = record.record
    link = {
        "account": crm_account(connection),
        "record": f"{record.word}:{found.id}",
        "owner": "user" if found.rep_owns else "teammate",
    }
    where = f"{PROVIDER_NAMES.get(connection.provider, '')} {record.word} {found.id}".strip()
    why = f"{where} changed as the user asked"
    subject_id = str(payload["subject_id"])
    if not isinstance(found, CrmDeal):
        link_crm(subject_id, link, why=why, today=today)
        return
    update_deal(subject_id, why=why, today=today, crm=link, **_deal_fields(payload, record, found))


def _deal_fields(payload: JsonObject, record: CrmEditable, found: CrmDeal) -> dict[str, Any]:
    held = record.values
    deal = deal_by_key(str(payload["subject_id"]))
    fields: dict[str, Any] = {}
    for field in payload["old"]:
        value = held.get(field, "")
        if field == "stage":
            fields["crm_stage"] = value or None
            if deal is not None:
                fields["stage"] = _moved(deal.stage, found.stage)
        elif field == "next_step":
            fields["next_step"] = value or None
        elif field == "close_date":
            fields["close"] = datetime.date.fromisoformat(value) if value else None
        elif field == "amount":
            currency = found.currency or (deal.currency if deal else None)
            amount = _number(value)
            if amount is not None and currency:
                fields.update(amount=amount, currency=currency.upper())
    return fields


def _moved(stage: str, crm: str) -> str:
    if stage in _CLOSED or crm == stage:
        return stage
    if crm in _CLOSED or stage not in _LADDER:
        return crm
    if crm in _LADDER and _LADDER.index(crm) > _LADDER.index(stage):
        return crm
    return stage


def _number(value: str) -> int | float | None:
    try:
        amount = Decimal(value)
    except InvalidOperation:
        return None
    return int(amount) if amount == amount.to_integral_value() else float(amount)
