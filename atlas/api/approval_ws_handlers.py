"""Approval card /ws RPC handlers (`approval.list`, `approval.decide`, reads, pictures)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

import httpx

from atlas.api import card_attention
from atlas.api.card_decisions import decide as _approval_decide
from atlas.api.card_decisions import decide_all as _approval_decide_all
from atlas.api.card_decisions import status as _approval_decision_status
from atlas.api.card_decisions import told_as_it_stands
from atlas.api.card_lists import cards_waiting
from atlas.api.card_views import card_viewed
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
from atlas.approvals import link_purchases, purchases
from atlas.approvals.approvals import AlreadyDecided, Changed, already_decided, check_revision
from atlas.approvals.card_refusals import CardRefused
from atlas.connections import link_spend
from atlas.connections.reach import Using, reach_by_id
from atlas.integrations import link
from atlas.integrations.errors import ProviderError
from atlas.store import purchases as purchase_store
from atlas.store import vault
from atlas.store.approvals import card_picture, find_card
from atlas.store.jobs import set_due_now
from atlas.vault_entries import PaymentCardDetails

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
            area=params.area,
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
    connection: RpcConnection, params: ApprovalSelectWalletParams
) -> ApprovalSelectWalletResult:
    database = connection.database
    now = connection.accounts.clock().timestamp()
    card = _pending_purchase_card(database, params.approval_id)
    try:
        check_revision(card, params.expected_revision)
        purchases.check_not_expired(card, now)
        updated_payload, conn_id, acct = _prepared_wallet_switch(connection, card, params.wallet_id)
    except Changed as error:
        told_as_it_stands(connection, params.approval_id)
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    except AlreadyDecided as error:
        raise RpcError(RpcErrorCode.ALREADY_DECIDED, str(error)) from error
    except CardRefused as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error

    updated_payload = await _reconcile_link_transition(
        connection, card, params.wallet_id, conn_id, updated_payload
    )
    updated = purchases.switch_wallet(
        database,
        card.id,
        purchases.WalletSwitch(
            payload=updated_payload,
            connection_id=conn_id,
            account=acct,
            expected_revision=params.expected_revision,
        ),
    )
    if updated is None:
        told_as_it_stands(connection, params.approval_id)
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS, "This card changed or was decided before switching wallet."
        )
    if purchases.provider(updated.payload) == purchases.LINK:
        set_due_now(database, purchase_store.JOB, now=now)
    connection.accounts.desk.published(updated)
    return ApprovalSelectWalletResult(card=card_viewed(database, updated, now=now))


def _pending_purchase_card(database: Any, approval_id: str) -> purchases.Card:
    card = find_card(database, approval_id)
    if card is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "This card is no longer available.")
    if card.kind != "finance.buy":
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Only purchase cards can switch wallets.")
    if card.status != "pending":
        error = already_decided(database, card.id)
        raise RpcError(RpcErrorCode.ALREADY_DECIDED, str(error))
    return card


async def _reconcile_link_transition(
    connection: RpcConnection,
    card: purchases.Card,
    wallet_id: str,
    conn_id: str | None,
    payload: dict[str, Any],
) -> dict[str, Any]:
    using = Using(connection.database, connection.accounts.providers, connection.accounts.clock)
    if purchases.provider(card.payload) == purchases.LINK and card.payload.get("spend_request"):
        if purchases.provider(payload) != purchases.LINK:
            await link_purchases.cancel(card, using)
            payload.pop("spend_request", None)
            payload.pop("link_status", None)
        return payload
    if purchases.provider(payload) == purchases.LINK and not payload.get("spend_request"):
        return await _attach_link_spend(using, card.id, wallet_id, conn_id, payload)
    return payload


def _prepared_wallet_switch(
    connection: RpcConnection, card: purchases.Card, wallet_id: str
) -> tuple[dict[str, Any], str | None, str]:
    payload = card.payload
    raw_options = [
        cast(dict[str, Any], opt)
        for opt in cast(list[object], payload.get("wallet_options") or [])
        if isinstance(opt, dict)
    ]
    selected_opt = next((opt for opt in raw_options if str(opt.get("id")) == wallet_id), None)
    if selected_opt is None:
        raise CardRefused("That payment option is not on this checkout card.")
    targets = cast(dict[str, Any], payload.get("wallet_targets") or {})
    target = targets.get(wallet_id)
    target_map = cast(dict[str, Any], target) if isinstance(target, dict) else {}
    provider = str(target_map.get("provider") or selected_opt.get("provider") or purchases.LINK)
    app = str(target_map.get("app") or _default_app(provider))
    conn_raw = target_map.get("connection_id")
    conn_id = str(conn_raw) if isinstance(conn_raw, str) and conn_raw else None
    shown_card = _checked_target_card(
        connection, provider, wallet_id, selected_opt, target_map.get("card")
    )
    account = str(
        target_map.get("account")
        or shown_card.get("label")
        or selected_opt.get("label")
        or card.account
    )
    if provider in purchases.VAULT_PROVIDERS:
        conn_id = None
    updated_options = [{**opt, "selected": str(opt.get("id")) == wallet_id} for opt in raw_options]
    next_payload: dict[str, Any] = {
        **payload,
        "provider": provider,
        "app": app,
        "card": shown_card,
        "wallet_options": updated_options,
    }
    return next_payload, conn_id, account


def _checked_target_card(
    connection: RpcConnection,
    provider: str,
    wallet_id: str,
    opt: dict[str, Any],
    existing_card: object,
) -> dict[str, Any]:
    if provider in purchases.VAULT_PROVIDERS:
        card_map = cast(dict[str, Any], existing_card) if isinstance(existing_card, dict) else {}
        entry_id = str(card_map.get("id") or wallet_id.removeprefix("vault:"))
        opened: PaymentCardDetails | None = None
        try:
            opened = vault.payment_card(connection.database, entry_id)
            return purchases.vault_card_shown(
                vault.VaultEntry(entry_id, "payment_card", opened, 0.0, 0.0)
            )
        except (vault.NoSuchEntry, vault.EntryUnreadable, vault.VaultUnavailable) as error:
            raise CardRefused(f"That Vault card can't be used right now: {error}") from error
        finally:
            del opened
    if isinstance(existing_card, dict):
        return cast(dict[str, Any], existing_card)
    return {
        "id": wallet_id.split(":", 1)[-1],
        "brand": str(opt.get("brand") or "Card"),
        "last4": str(opt.get("last4") or ""),
    }


def _default_app(provider: str) -> str:
    if provider == purchases.RAMP:
        return "Ramp"
    if provider == purchases.SHOP_PAY:
        return "Shop Pay"
    if provider == purchases.VAULT_CARD:
        return "Vault"
    return "Link"


async def _attach_link_spend(
    using: Using,
    card_id: str,
    wallet_id: str,
    conn_id: str | None,
    payload: dict[str, Any],
) -> dict[str, Any]:
    reach = reach_by_id(using, conn_id) if conn_id else None
    if reach is None:
        raise CardRefused("Link is disconnected, so it can't be selected.")
    next_payload = {**payload, "test": link.test_mode()}
    asked = purchases.spend_ask(next_payload, test=bool(next_payload["test"]))
    try:
        made = await link_spend.create(reach, asked, once=f"{card_id}:{wallet_id}")
    except (ProviderError, httpx.HTTPError) as error:
        raise CardRefused(f"Link couldn't prepare that card: {error}") from error
    return {**next_payload, "spend_request": made.id, "link_status": made.status}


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
