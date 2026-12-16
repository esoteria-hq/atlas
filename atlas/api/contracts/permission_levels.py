"""A connector page's actions and their permission levels: each connected account's actions
(permission_levels.read), each with its toggle, its level and, on an action that makes drafts,
Drafts off, changed one at a time by the user's own request (permission_levels.set), which
answers the account's actions as the engine now keeps them; and Send without a draft from
now on on an email or Slack draft card (approval.drafts_off), which turns Drafts off for the
account's sends the card is one of; and the rule beside it on that card's menu
(approval.save_send_rule), which saves an Allow automatically rule for exactly the card's
recipients."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.approval_email import EmailEdits
from atlas.api.contracts.approvals import ApprovalCard
from atlas.api.contracts.request_keys import Keyed

# The level picker's choices; Off is the toggle (`enabled`), and the level stays while it is off.
type PermissionLevelChoice = Literal["always_allow", "auto_review", "needs_approval"]
# Whether a permission change applies across all connected accounts of the same service or only
# this account.
type PermissionScope = Literal["service", "account"]
# What the action does there: reads, keeps a private draft nobody else sees, changes, sends or
# spends.
type ActionEffect = Literal["reads", "drafts", "changes", "sends", "spends"]


class ConnectorActionView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(description="Atlas's tool name, or the app's or MCP server's own action id.")
    label: str
    about: str = Field(description="The app's or server's own words for it; empty for Atlas's own.")
    effect: ActionEffect
    enabled: bool
    level: PermissionLevelChoice
    leveled: bool = Field(
        description=(
            "False for an action that only reads or keeps a private draft, which never "
            "waits for review, and for one that always asks: either has only its toggle."
        )
    )
    always_asks: bool = Field(
        description=(
            "Every call brings the user a card whatever the level (a purchase, a change "
            "in a money app)."
        )
    )
    makes_drafts: bool = Field(
        description=(
            "Gmail's and Outlook's Send email, Slack's Send messages: the row offers Drafts off."
        )
    )
    drafts_off: bool


class PermissionLevelsView(BaseModel):
    """The account's actions in the order its page lists them; empty for one gone."""

    model_config = ConfigDict(extra="forbid")
    connection_id: str
    actions: list[ConnectorActionView]
    revision: int | None = Field(
        default=None,
        description=(
            "A custom or hosted MCP connection's tool revision, which switching a tool on "
            "must name; None for any other connection."
        ),
    )
    sibling_accounts: int = Field(
        default=0,
        description=(
            "Number of other connected accounts of the same app or MCP server that share "
            "service-wide policy changes."
        ),
    )


class PermissionLevelsReadParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    connection_id: str


class PermissionLevelSetParams(Keyed):
    """What changes on one row; what is left out stays as it is."""

    model_config = ConfigDict(extra="forbid")
    connection_id: str
    action: str
    enabled: bool | None = None
    level: PermissionLevelChoice | None = None
    drafts_off: bool | None = None
    expected_revision: int | None = Field(
        default=None,
        description=(
            "Switching a custom MCP tool on: the revision the page showed, so a tool "
            "whose definition changed since is never switched on unseen."
        ),
    )
    scope: PermissionScope = Field(
        default="service",
        description=(
            'Whether this change applies across every connected account of this service ("service")'
            ' or only this connection ("account").'
        ),
    )


class ApprovalDraftsOffParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    approval_id: str


class ApprovalDraftsOffResult(BaseModel):
    """The card as it now reads (`draft_mode` "send"); it still waits for the user's Send."""

    model_config = ConfigDict(extra="forbid")
    card: ApprovalCard


class ApprovalSaveSendRuleParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    approval_id: str


class ApprovalSaveSendRuleResult(BaseModel):
    """The card as it now reads (`draft_rule_saved` true); it still waits for the user's Send."""

    model_config = ConfigDict(extra="forbid")
    card: ApprovalCard


class ApprovalSendRuleParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approval_id: str
    edits: EmailEdits | None = Field(
        default=None,
        description=(
            "The recipients the user typed on the waiting card; null reads the card as it is."
        ),
    )


class ApprovalSendRuleResult(BaseModel):
    """The sentence Allow these recipients would save for the card sent with `edits`, as the
    engine words it; null when it offers none (no one to name, past the floor, Drafts off)."""

    model_config = ConfigDict(extra="forbid")
    rule: str | None
    why_not: str | None = Field(
        default=None,
        description=(
            "Why `rule` is null for the recipients typed, in a few of the user's words "
            '("more than 10 people", "no one to name"); null when there is a rule, or '
            "Drafts off is why."
        ),
    )
