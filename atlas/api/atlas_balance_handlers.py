"""The Atlas balance over /ws (ws.HANDLERS takes it from BALANCE_ANSWERS): `balance.read`, the
ledger `atlas.store.atlas_balance` keeps, as Settings → Account shows it."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas.api.contracts.atlas_balance import AtlasBalance, BalanceEntry, BalanceReadParams
from atlas.api.contracts.registry_balance import BALANCE_READ
from atlas.api.method_answers import answered_by
from atlas.store import atlas_balance

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def read(connection: RpcConnection, params: BalanceReadParams) -> AtlasBalance:
    balance = atlas_balance.read(connection.database)
    return AtlasBalance(
        available_micro_usd=balance.available,
        held_micro_usd=balance.held,
        entries=[
            BalanceEntry(
                id=entry.id,
                kind=entry.kind,
                amount_micro_usd=entry.amount,
                at=entry.at,
                quote_id=entry.quote_id,
            )
            for entry in balance.entries
        ],
    )


BALANCE_ANSWERS = (answered_by(BALANCE_READ, read),)
