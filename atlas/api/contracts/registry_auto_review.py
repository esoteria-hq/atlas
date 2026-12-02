"""Settings → Auto-review's RPC descriptors: the user's Auto Review rules (Auto Review itself
is always on)."""

from atlas.api.contracts.auto_review import (
    AutoReviewAddRuleParams,
    AutoReviewEditRuleParams,
    AutoReviewReadParams,
    AutoReviewRemoveRuleParams,
    AutoReviewSettings,
)
from atlas.api.contracts.registry_types import MethodContract

AUTO_REVIEW_READ = MethodContract(
    "auto_review.read",
    AutoReviewReadParams,
    AutoReviewSettings,
    "The user's Auto Review rules, Allow automatically and Ask first, each oldest first.",
)
AUTO_REVIEW_ADD_RULE = MethodContract(
    "auto_review.add_rule",
    AutoReviewAddRuleParams,
    AutoReviewSettings,
    "Save a rule the user typed in Settings to one list. The same words already in that list"
    " add nothing; a rule with no words is refused (invalid params).",
)
AUTO_REVIEW_EDIT_RULE = MethodContract(
    "auto_review.edit_rule",
    AutoReviewEditRuleParams,
    AutoReviewSettings,
    "Change a rule's words or move it to the other list; it keeps where it came from. A rule"
    " that is gone, or one with no words, is refused (invalid params).",
)
AUTO_REVIEW_REMOVE_RULE = MethodContract(
    "auto_review.remove_rule",
    AutoReviewRemoveRuleParams,
    AutoReviewSettings,
    "Remove a rule; one already gone changes nothing.",
)

AUTO_REVIEW_METHODS = (
    AUTO_REVIEW_READ,
    AUTO_REVIEW_ADD_RULE,
    AUTO_REVIEW_EDIT_RULE,
    AUTO_REVIEW_REMOVE_RULE,
)
