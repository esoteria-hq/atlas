"""This computer's passkey over /ws (ws.HANDLERS takes them from PASSKEY_ANSWERS): registering it
once, and the challenge an Approve on a card that spends is signed over. The signature itself is
checked by `approval.decide` (`approvals.spend_approval.check`), never here."""

from __future__ import annotations

import base64
import binascii
from typing import TYPE_CHECKING

from atlas.api import card_bodies
from atlas.api.contracts.passkeys import (
    PasskeyBeginParams,
    PasskeyBeginResult,
    PasskeyRegisterParams,
    PasskeyRegisterResult,
)
from atlas.api.contracts.registry_passkeys import PASSKEY_BEGIN, PASSKEY_REGISTER
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import answered_by
from atlas.api.rpc_errors import RpcError
from atlas.approvals import approvals, spend_approval
from atlas.store import failed_cards, passkeys
from atlas.store.approvals import Card, JsonObject, find_card

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def begin(connection: RpcConnection, params: PasskeyBeginParams) -> PasskeyBeginResult:
    database, now = connection.database, connection.accounts.clock().timestamp()
    try:
        card, payload, charge = _charged(connection, params)
    except approvals.CardRefused as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    shown = card_bodies.charge_shown(card.kind, payload, charge)
    try:
        issued = spend_approval.challenge(
            database, card, payload, device_id=params.device_id, now=now
        )
    except spend_approval.NoPasskey:
        return PasskeyBeginResult(registered=False, charge=shown)
    except approvals.CardRefused as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    return PasskeyBeginResult(
        registered=True,
        charge=shown,
        challenge_id=issued.id,
        challenge=base64.b64encode(issued.challenge).decode(),
    )


async def register(
    connection: RpcConnection, params: PasskeyRegisterParams
) -> PasskeyRegisterResult:
    try:
        public_key = base64.b64decode(params.public_key, validate=True)
    except binascii.Error:
        public_key = b""
    if not spend_approval.fits(public_key, params.algorithm):
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "That isn't a passkey Atlas can check.")
    try:
        passkeys.register(
            connection.database,
            params.device_id,
            public_key,
            params.algorithm,
            now=connection.accounts.clock().timestamp(),
        )
    except passkeys.AlreadyRegistered as error:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS, "This computer already has a passkey for purchases."
        ) from error
    return PasskeyRegisterResult()


def _charged(
    connection: RpcConnection, params: PasskeyBeginParams
) -> tuple[Card, JsonObject, spend_approval.Charge]:
    """The card about to be decided, its payload as the edits make it and what it pays. Raises
    approvals.CardRefused for a card that isn't waiting, has changed, can't take the edits or
    pays nothing."""
    card = _deciding(connection, params.approval_id)
    approvals.check_revision(card, params.expected_revision)
    edits = params.edits.model_dump(exclude_none=True) if params.edits else {}
    payload = approvals.edited(card, edits) if card.status == "pending" else card.payload
    charge = spend_approval.charge_of(card.kind, payload)
    if charge is None:
        raise approvals.CardRefused("This card doesn't pay for anything.")
    return card, payload, charge


def _deciding(connection: RpcConnection, card_id: str) -> Card:
    """The card an Approve or a Try again is about to decide: waiting, or stuck after a yes that
    failed with nothing gone. Raises approvals.CardRefused otherwise."""
    card = find_card(connection.database, card_id)
    if card and card.status == "failed" and failed_cards.stuck(connection.database, [card.id]):
        return card
    if card is None or card.status != "pending":
        raise approvals.CardRefused("This card is no longer waiting for you.")
    return card


PASSKEY_ANSWERS = (
    answered_by(PASSKEY_BEGIN, begin),
    answered_by(PASSKEY_REGISTER, register),
)
