"""A connector page's RPC descriptors: each connected account's actions and their levels; and a
draft card's menu, Drafts off and the rule for its recipients."""

from atlas.api.contracts.permission_levels import (
    ApprovalDraftsOffParams,
    ApprovalDraftsOffResult,
    ApprovalSaveSendRuleParams,
    ApprovalSaveSendRuleResult,
    ApprovalSendRuleParams,
    ApprovalSendRuleResult,
    PermissionLevelSetParams,
    PermissionLevelsReadParams,
    PermissionLevelsView,
)
from atlas.api.contracts.registry_types import MethodContract

PERMISSION_LEVELS_READ = MethodContract(
    "permission_levels.read",
    PermissionLevelsReadParams,
    PermissionLevelsView,
    "The account's actions, each with its toggle (on at first), its level (Auto-review at"
    " first) and, on one that makes drafts, Drafts off (off at first).",
)
PERMISSION_LEVELS_SET = MethodContract(
    "permission_levels.set",
    PermissionLevelSetParams,
    PermissionLevelsView,
    "Change one action's toggle, level or Drafts off; what is left out stays. An action the"
    " account doesn't have, a level on one that only reads, or Drafts off on one that makes"
    " no drafts, is refused (invalid params).",
)
APPROVAL_DRAFTS_OFF = MethodContract(
    "approval.drafts_off",
    ApprovalDraftsOffParams,
    ApprovalDraftsOffResult,
    "Send without a draft from now on, on an email or Slack draft card: turns Drafts off for"
    " that account's sends, so the next one goes with no draft card after Auto Review. The"
    " card itself still waits for the user's Send. Any other card, or one with no account,"
    " is refused (invalid params).",
)
APPROVAL_SAVE_SEND_RULE = MethodContract(
    "approval.save_send_rule",
    ApprovalSaveSendRuleParams,
    ApprovalSaveSendRuleResult,
    "The rule on an email or Slack draft card's menu (its `draft_rule`): saved to Allow"
    " automatically as from a draft card, so later sends to exactly those recipients may go"
    " with no draft card after Auto Review, the floor still holding. The card itself still"
    " waits for the user's Send; the same rule already saved adds nothing. A card that offers"
    " no rule is refused (invalid params).",
)
APPROVAL_SEND_RULE = MethodContract(
    "approval.send_rule",
    ApprovalSendRuleParams,
    ApprovalSendRuleResult,
    "Reads the sentence Allow these recipients on an email or Slack draft card would save if"
    " the card went with `edits` (the recipients typed on it), worded exactly as a Send"
    " carrying it saves it; null when it would save none. Changes nothing. An unknown card,"
    " or edits it can't take, is refused (invalid params).",
)

PERMISSION_LEVEL_METHODS = (
    PERMISSION_LEVELS_READ,
    PERMISSION_LEVELS_SET,
    APPROVAL_DRAFTS_OFF,
    APPROVAL_SAVE_SEND_RULE,
    APPROVAL_SEND_RULE,
)
