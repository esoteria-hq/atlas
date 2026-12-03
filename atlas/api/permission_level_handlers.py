"""A connector page's actions over /ws (ws.HANDLERS takes them from PERMISSION_LEVEL_ANSWERS):
each connected account's actions (`atlas.tools.connector_actions`) with the permission level the
user set on each (`atlas.store.permission_levels`), read and changed only by the user's own
request; and an email or Slack draft card's menu (`draft_mode`): Send without a draft from now
on (`approval.drafts_off`), which turns that account's drafts off, and the Allow automatically
rule for exactly its recipients (`approval.save_send_rule`), saved at once as from a draft card
(the menu now sends it with the Send instead: `approval_cards`), and that rule's sentence for the
recipients the user typed (`approval.send_rule`), read only, so the card shows what will be
saved."""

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
from atlas.api.contracts.registry_permission_levels import (
    APPROVAL_DRAFTS_OFF,
    APPROVAL_SAVE_SEND_RULE,
    APPROVAL_SEND_RULE,
    PERMISSION_LEVELS_READ,
    PERMISSION_LEVELS_SET,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import after_the_answer, answered_by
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
    # A page that still shows an Atlas tool's old name sets the tool it is now; an app's own
    # action keeps its id, though Atlas once had a tool by that name (GitHub's delete_file).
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
        connection_id=connection_id, actions=rows, revision=_revision(connection, connection_id)
    )


def _revision(connection: RpcConnection, connection_id: str) -> int | None:
    try:
        return custom_mcp.get(connection.database, connection_id).revision
    except ValueError:
        return None


PERMISSION_LEVEL_ANSWERS = (
    answered_by(PERMISSION_LEVELS_READ, read),
    answered_by(PERMISSION_LEVELS_SET, set_level),
    answered_by(APPROVAL_DRAFTS_OFF, drafts_off),
    answered_by(APPROVAL_SAVE_SEND_RULE, save_send_rule),
    answered_by(APPROVAL_SEND_RULE, send_rule),
)
