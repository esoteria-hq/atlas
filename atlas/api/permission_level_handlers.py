"""A connector page's actions and permission levels over /ws, and a draft card's menu."""

from __future__ import annotations

from dataclasses import replace
from functools import partial
from typing import TYPE_CHECKING

from atlas.api import draft_mode
from atlas.api.card_views import card_viewed
from atlas.api.contracts.permission_levels import (
    ApprovalDraftsOffParams,
    ApprovalDraftsOffResult,
    ApprovalSaveSendRuleParams,
    ApprovalSaveSendRuleResult,
    ApprovalSendRuleParams,
    ApprovalSendRuleResult,
    ConnectorActionView,
    PermissionLevelSetParams,
    PermissionLevelsReadParams,
    PermissionLevelsView,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import after_the_answer, rpc
from atlas.api.rpc_errors import RpcError
from atlas.approvals import approvals
from atlas.connections.reach import Using
from atlas.connector_action_words import own_action
from atlas.store import custom_mcp, permission_levels
from atlas.store.approvals import find_card
from atlas.tools.connector_actions import ConnectorAction, actions_of

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def read(
    connection: RpcConnection, params: PermissionLevelsReadParams
) -> PermissionLevelsView:
    return _view(connection, params.connection_id, await _actions(connection, params.connection_id))


async def set_level(
    connection: RpcConnection, params: PermissionLevelSetParams
) -> PermissionLevelsView:
    actions = await _actions(connection, params.connection_id)
    action = next((a for a in actions if a.id == params.action), None) or next(
        (a for a in actions if a.id == own_action(params.action)), None
    )
    if action is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "This account has no such action.")
    if params.level is not None and action.always_asks:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS, "This action always asks you first, so it has no level."
        )
    if params.level is not None and not action.leveled:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "An action that only reads has no level.")
    if params.drafts_off is not None and not action.makes_drafts:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "This action makes no drafts.")
    revision = _revision(connection, params.connection_id)
    if params.enabled and revision is not None and params.expected_revision != revision:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "Tools changed. Refresh and review their current definitions before switching one on.",
        )
    try:
        permission_levels.set_permission(
            connection.database,
            params.connection_id,
            action.id,
            enabled=params.enabled,
            level=params.level,
            drafts_off=params.drafts_off,
            now=connection.accounts.clock().timestamp(),
            sync_siblings=params.scope == "service",
        )
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    return _view(connection, params.connection_id, actions)


async def drafts_off(
    connection: RpcConnection, params: ApprovalDraftsOffParams
) -> ApprovalDraftsOffResult:
    database, now = connection.database, connection.accounts.clock().timestamp()
    card = find_card(database, params.approval_id)
    if card is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"No approval card '{params.approval_id}'.")
    try:
        draft_mode.drafts_off(database, card, now=now)
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    after_the_answer(partial(connection.accounts.desk.published, card))
    return ApprovalDraftsOffResult(card=card_viewed(database, card, now=now))


async def save_send_rule(
    connection: RpcConnection, params: ApprovalSaveSendRuleParams
) -> ApprovalSaveSendRuleResult:
    database, now = connection.database, connection.accounts.clock().timestamp()
    card = find_card(database, params.approval_id)
    if card is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"No approval card '{params.approval_id}'.")
    try:
        draft_mode.save_send_rule(database, card, now=now)
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    after_the_answer(partial(connection.accounts.desk.published, card))
    return ApprovalSaveSendRuleResult(card=card_viewed(database, card, now=now))


async def send_rule(
    connection: RpcConnection, params: ApprovalSendRuleParams
) -> ApprovalSendRuleResult:
    card = find_card(connection.database, params.approval_id)
    if card is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"No approval card '{params.approval_id}'.")
    edits = params.edits.model_dump(exclude_none=True) if params.edits else {}
    try:
        going = replace(card, payload=approvals.edited(card, edits))
    except approvals.CardRefused as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    rule = draft_mode.offered_send_rule(connection.database, going)
    why_not = draft_mode.why_no_send_rule(going) if rule is None else None
    return ApprovalSendRuleResult(rule=rule, why_not=why_not)


async def _actions(connection: RpcConnection, connection_id: str) -> list[ConnectorAction]:
    accounts = connection.accounts
    return await actions_of(
        Using(connection.database, accounts.providers, accounts.clock), connection_id
    )


def _view(
    connection: RpcConnection, connection_id: str, actions: list[ConnectorAction]
) -> PermissionLevelsView:
    rows: list[ConnectorActionView] = []
    for action in actions:
        permission = permission_levels.permission(connection.database, connection_id, action.id)
        rows.append(
            ConnectorActionView(
                id=action.id,
                label=action.label,
                about=action.about,
                effect=action.effect,
                enabled=permission.enabled,
                level=permission.level,
                leveled=action.offers_level,
                always_asks=action.always_asks,
                makes_drafts=action.makes_drafts,
                drafts_off=permission.drafts_off,
            )
        )
    return PermissionLevelsView(
        connection_id=connection_id,
        actions=rows,
        revision=_revision(connection, connection_id),
        sibling_accounts=len(
            permission_levels.sibling_connection_ids(connection.database, connection_id)
        ),
    )


def _revision(connection: RpcConnection, connection_id: str) -> int | None:
    try:
        return custom_mcp.get(connection.database, connection_id).revision
    except ValueError:
        return None


PERMISSION_LEVEL_ANSWERS = (
    rpc(
        "permission_levels.read",
        read,
        (
            "The account's actions, each with its toggle (on at first), its level (Auto-review"
            " at first) and, on one that makes drafts, Drafts off (off at first)."
        ),
    ),
    rpc(
        "permission_levels.set",
        set_level,
        (
            "Change one action's toggle, level or Drafts off; what is left out stays. An action"
            " the account doesn't have, a level on one that only reads, or Drafts off on one"
            " that makes no drafts, is refused (invalid params)."
        ),
    ),
    rpc(
        "approval.drafts_off",
        drafts_off,
        (
            "Send without a draft from now on, on an email or Slack draft card: turns Drafts"
            " off for that account's sends, so the next one goes with no draft card after Auto"
            " Review. The card itself still waits for the user's Send. Any other card, or one"
            " with no account, is refused (invalid params)."
        ),
    ),
    rpc(
        "approval.save_send_rule",
        save_send_rule,
        (
            "The rule on an email or Slack draft card's menu (its `draft_rule`): saved to Allow"
            " automatically as from a draft card, so later sends to exactly those recipients"
            " may go with no draft card after Auto Review, the floor still holding. The card"
            " itself still waits for the user's Send; the same rule already saved adds nothing."
            " A card that offers no rule is refused (invalid params)."
        ),
    ),
    rpc(
        "approval.send_rule",
        send_rule,
        (
            "Reads the sentence Allow these recipients on an email or Slack draft card would"
            " save if the card went with `edits` (the recipients typed on it), worded exactly"
            " as a Send carrying it saves it; null when it would save none. Changes nothing. An"
            " unknown card, or edits it can't take, is refused (invalid params)."
        ),
    ),
)
