"""Approval card /ws RPC handlers (`approval.list`, `approval.decide`, reads, pictures)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas.api import card_attention
from atlas.api.card_decisions import decide as _approval_decide
from atlas.api.card_decisions import decide_all as _approval_decide_all
from atlas.api.card_decisions import status as _approval_decision_status
from atlas.api.card_lists import cards_waiting
from atlas.api.contracts.approval_email import (
    ApprovalOriginalParams,
    ApprovalOriginalResult,
    ApprovalThreadParams,
    ApprovalThreadResult,
    CardFileReadParams,
    CardFileReadResult,
)
from atlas.api.contracts.approvals import (
    ApprovalListParams,
    ApprovalListResult,
    ApprovalPictureParams,
    ApprovalPictureResult,
    ApprovalSelectWalletParams,
    ApprovalSelectWalletResult,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.approvals.card_refusals import CardRefused
from atlas.store.approvals import card_picture

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def _approval_list(
    connection: RpcConnection, params: ApprovalListParams
) -> ApprovalListResult:
    now = connection.accounts.clock().timestamp()
    card_attention.wake(connection.database, now, connection.accounts.desk)
    return ApprovalListResult(
        cards=cards_waiting(
            connection.database,
            now=now,
            set_aside=params.set_aside,
            include_recent=params.include_recent,
        )
    )


async def _approval_original(
    connection: RpcConnection, params: ApprovalOriginalParams
) -> ApprovalOriginalResult:
    try:
        return await connection.accounts.desk.reads.original(
            params.approval_id, params.message_id, pictures=params.pictures, quoted=params.quoted
        )
    except CardRefused as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error


async def _approval_thread(
    connection: RpcConnection, params: ApprovalThreadParams
) -> ApprovalThreadResult:
    try:
        return await connection.accounts.desk.reads.thread(params.approval_id)
    except CardRefused as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error


async def _approval_card_file(
    connection: RpcConnection, params: CardFileReadParams
) -> CardFileReadResult:
    try:
        return await connection.accounts.desk.reads.card_file(
            params.approval_id, params.index, params.offset, params.name
        )
    except CardRefused as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error


async def _approval_picture(
    connection: RpcConnection, params: ApprovalPictureParams
) -> ApprovalPictureResult:
    picture = card_picture(connection.database, params.approval_id)
    if picture is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "This card has no picture.")
    return ApprovalPictureResult(jpeg=picture)


async def _approval_select_wallet(
    _connection: RpcConnection, _params: ApprovalSelectWalletParams
) -> ApprovalSelectWalletResult:
    raise RpcError(RpcErrorCode.UNAVAILABLE, "Wallet switcher not initialized.")


APPROVAL_WS_ANSWERS = (
    rpc(
        "approval.list",
        _approval_list,
        (
            "Every approval card waiting for the user's decision, whichever session proposed it"
            " (a chat, a Compose press), newest first: the Approvals page. Cards proposed and"
            " changed later reach every client as approval.request and approval.update."
        ),
    ),
    rpc(
        "approval.decide",
        _approval_decide,
        (
            "The user's decision on an approval card: approve (with their edits, if any),"
            " not_now (set aside until the next 8am in their time zone, still waiting for their"
            " yes) or dismiss, pressed or spoken (`by`, kept with the card). A yes answers with"
            " the card sending, and its outcome follows as approval.update; a card is done at"
            " most once, so a second decision is refused (already decided). A spoken approve on"
            " a click-only card is refused (needs a click) and changes nothing. An approve or"
            " try_again on a card with a `charge` needs `passkey`, the signature over a"
            " `passkey.begin` challenge for it, else it is refused (needs a passkey) and"
            " changes nothing; only a pressed one ever pays. An unknown card, or an edit the"
            " card doesn't allow, is refused (invalid params)."
        ),
    ),
    rpc(
        "approval.decide_all",
        _approval_decide_all,
        (
            "The user's press on a card group's Allow all (Send all) or Deny all (Dismiss all):"
            " each card still waiting in the first card's group is decided as approval.decide"
            " decides a pressed one, in the order given, each checked as any yes is. A card no"
            " longer in that group, or whose own decision is refused, is left as it was and"
            " named with why. Only a press: the params take no `by`, so a spoken approve all is"
            " refused (invalid params). A first card that keeps a card of its own (no group) is"
            " refused and changes nothing."
        ),
    ),
    rpc(
        "approval.decision_status",
        _approval_decision_status,
        (
            "Read the current card for an accepted decision identity; null when none is"
            " recorded. Never admits, repeats or retries an external action."
        ),
    ),
    rpc(
        "approval.picture",
        _approval_picture,
        (
            "A browser.send card's picture of the page Atlas filled. A card without one, or an"
            " unknown card, is refused (invalid params)."
        ),
    ),
    rpc(
        "approval.select_wallet",
        _approval_select_wallet,
        "Select the funding card or wallet for a pending purchase card and bump its revision.",
    ),
    rpc(
        "approval.original",
        _approval_original,
        (
            "A message of a reply card's thread (the one it answers unless named), whole, read"
            " from the user's mailbox. A card that isn't a reply, or whose email can't be read,"
            " is refused (invalid params)."
        ),
    ),
    rpc(
        "approval.thread",
        _approval_thread,
        (
            "Each message of a reply card's thread, oldest first, read from the user's mailbox."
            " A card that isn't a reply, or whose thread can't be read, is refused (invalid"
            " params)."
        ),
    ),
    rpc(
        "approval.card_file",
        _approval_card_file,
        (
            "A chunk of a card's file (an email's attachment, a Slack message's or a text's"
            " file), fetched as it would be to send. A card or file that isn't there, or a file"
            " that can't be fetched, is refused (invalid params)."
        ),
    ),
)
