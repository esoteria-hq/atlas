"""Settings → Auto-review's methods: the user's Auto Review rules, read (auto_review.read) and
changed by the user's own request (auto_review.add_rule, edit_rule, remove_rule). Each change
answers both lists as the engine now keeps them. Auto Review itself is always on: there is no
switch."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed

# The rule's list: Allow automatically, or Ask first, which wins when both match.
type AutoReviewRuleKind = Literal["allow_automatically", "ask_first"]
# Where the user saved it: typed in Settings, Always allow on a card, an "Add rule?" card in chat,
# or a draft card's menu (approval.save_send_rule).
type AutoReviewRuleSource = Literal["settings", "card", "chat", "draft_card"]
# Where its words came from (Grok's `text_source`): the user's typing (added or edited in
# Settings), the reviewer's suggestion an Always allow saved, a draft card's sentence for its
# recipients, or an "Add rule?" card drawn from the user's request in chat.
type AutoReviewRuleTextSource = Literal[
    "USER_TYPED", "SERVER_PROPOSAL", "RECIPIENTS_RULE", "CHAT_REQUEST"
]

# One sentence, or a short paragraph at most.
_RULE_CHARS = 1000


class AutoReviewRule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    text: str
    kind: AutoReviewRuleKind
    source: AutoReviewRuleSource
    # Unix seconds.
    created_at: float
    # Always set by the engine; optional only for older desktops' fakes.
    text_source: AutoReviewRuleTextSource | None = None


class AutoReviewSettings(BaseModel):
    """Each list oldest first, empty for a new profile."""

    model_config = ConfigDict(extra="forbid")
    allow_automatically: list[AutoReviewRule]
    ask_first: list[AutoReviewRule]


class AutoReviewReadParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AutoReviewAddRuleParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(max_length=_RULE_CHARS)
    kind: AutoReviewRuleKind


class AutoReviewEditRuleParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    rule_id: str
    text: str = Field(max_length=_RULE_CHARS)
    kind: AutoReviewRuleKind


class AutoReviewRemoveRuleParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    rule_id: str
