"""Settings → Auto-review over /ws (ws.HANDLERS takes them from AUTO_REVIEW_ANSWERS): the user's
Auto Review rules (`atlas.store.auto_review_rules`), read and changed only by the
user's own request, so a rule saved here always says it came from Settings, and its words, added or
edited here, are the user's own (`USER_TYPED`)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas.api.contracts.auto_review import (
    AutoReviewAddRuleParams,
    AutoReviewEditRuleParams,
    AutoReviewReadParams,
    AutoReviewRemoveRuleParams,
    AutoReviewRule,
    AutoReviewSettings,
)
from atlas.api.contracts.registry_auto_review import (
    AUTO_REVIEW_ADD_RULE,
    AUTO_REVIEW_EDIT_RULE,
    AUTO_REVIEW_READ,
    AUTO_REVIEW_REMOVE_RULE,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import answered_by
from atlas.api.rpc_errors import RpcError
from atlas.store import auto_review_rules as rules

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def read(connection: RpcConnection, _: AutoReviewReadParams) -> AutoReviewSettings:
    return _settings(connection)


async def add_rule(
    connection: RpcConnection, params: AutoReviewAddRuleParams
) -> AutoReviewSettings:
    try:
        rules.add_rule(
            connection.database,
            params.text,
            params.kind,
            "settings",
            now=connection.accounts.clock().timestamp(),
        )
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    return _settings(connection)


async def edit_rule(
    connection: RpcConnection, params: AutoReviewEditRuleParams
) -> AutoReviewSettings:
    try:
        edited = rules.edit_rule(
            connection.database, params.rule_id, params.text, params.kind, "USER_TYPED"
        )
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    if edited is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "That rule is gone.")
    return _settings(connection)


async def remove_rule(
    connection: RpcConnection, params: AutoReviewRemoveRuleParams
) -> AutoReviewSettings:
    rules.remove_rule(connection.database, params.rule_id)
    return _settings(connection)


def _settings(connection: RpcConnection) -> AutoReviewSettings:
    kept = rules.auto_review_rules(connection.database)
    return AutoReviewSettings(
        allow_automatically=[_wire(rule) for rule in kept.allow_automatically],
        ask_first=[_wire(rule) for rule in kept.ask_first],
    )


def _wire(rule: rules.AutoReviewRule) -> AutoReviewRule:
    return AutoReviewRule(
        id=rule.id,
        text=rule.text,
        kind=rule.kind,
        source=rule.source,
        created_at=rule.created_at,
        text_source=rule.text_source,
    )


AUTO_REVIEW_ANSWERS = (
    answered_by(AUTO_REVIEW_READ, read),
    answered_by(AUTO_REVIEW_ADD_RULE, add_rule),
    answered_by(AUTO_REVIEW_EDIT_RULE, edit_rule),
    answered_by(AUTO_REVIEW_REMOVE_RULE, remove_rule),
)
