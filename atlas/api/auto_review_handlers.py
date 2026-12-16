"""Settings → Auto-review over /ws: the user's Auto Review rules, changed only by the user."""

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
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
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
            connection.database,
            params.rule_id,
            params.text,
            params.kind,
            "USER_TYPED",
            now=connection.accounts.clock().timestamp(),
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
    rpc(
        "auto_review.read",
        read,
        ("The user's Auto Review rules, Allow automatically and Ask first, each oldest first."),
    ),
    rpc(
        "auto_review.add_rule",
        add_rule,
        (
            "Save a rule the user typed in Settings to one list. The same words already in that"
            " list add nothing; a rule with no words is refused (invalid params)."
        ),
    ),
    rpc(
        "auto_review.edit_rule",
        edit_rule,
        (
            "Change a rule's words or move it to the other list; it keeps where it came from. A"
            " rule that is gone, or one with no words, is refused (invalid params)."
        ),
    ),
    rpc("auto_review.remove_rule", remove_rule, "Remove a rule; one already gone changes nothing."),
)
