"""Settings › Auto-review › Texts over /ws (ws.HANDLERS takes them from TEXT_SEND_ANSWERS): Send
texts without asking switched, and the allowed recipients listed and removed
(`store.text_allowances`)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.text_sends import (
    AllowedRecipient,
    TextSends,
    TextSendsReadParams,
    TextSendsRemoveParams,
    TextSendsWithoutAskingParams,
)
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.store import text_allowances

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

_NOT_ALLOWED = "Atlas doesn't text that person without asking: there's nothing to remove."


async def read(connection: RpcConnection, _: TextSendsReadParams) -> TextSends:
    return _now(connection)


async def without_asking(
    connection: RpcConnection, params: TextSendsWithoutAskingParams
) -> TextSends:
    now = connection.accounts.clock().timestamp()
    text_allowances.set_without_asking(connection.database, params.on, now=now)
    return _now(connection)


async def remove_recipient(connection: RpcConnection, params: TextSendsRemoveParams) -> TextSends:
    if not text_allowances.remove(connection.database, params.handle):
        raise RpcError(RpcErrorCode.INVALID_PARAMS, _NOT_ALLOWED)
    return _now(connection)


def _now(connection: RpcConnection) -> TextSends:
    database = connection.database
    return TextSends(
        without_asking=text_allowances.without_asking(database),
        allowed_recipients=[
            AllowedRecipient(handle=each.handle, name=each.name, allowed_at=each.allowed_at)
            for each in text_allowances.listed(database)
        ],
    )


TEXT_SEND_ANSWERS = (
    rpc(
        "text_sends.read",
        read,
        (
            "Whether Text anyone without asking is on, and the allowed recipients by name:"
            " Atlas texts each without a card once Auto Review checks it."
        ),
    ),
    rpc(
        "text_sends.without_asking",
        without_asking,
        (
            "Turn Text anyone without asking on or off: on, every text to one person with no"
            " files goes without a card once Auto Review checks it. How texts go now."
        ),
    ),
    rpc(
        "text_sends.remove_recipient",
        remove_recipient,
        (
            "Remove one allowed recipient: Atlas's texts to them wait on their card again. How"
            " texts go now. A person not allowed is refused (invalid params)."
        ),
    ),
)
