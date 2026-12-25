"""Discriminated union of per-kind approval card bodies (`ApprovalCard.body`)."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.approval_actions import (
    ActionLine,
    ApiRequest,
    BrowserSend,
    CalendarChange,
    CrmChange,
    NoteAddition,
    SlackMessage,
    TextDraft,
    ToolAction,
)
from atlas.api.contracts.approval_email import EmailDraft
from atlas.api.contracts.approval_money import (
    AppActionSpend,
    AppLaunch,
    CampaignSend,
    CreditSpend,
    FinanceChange,
    FinancePurchase,
)
from atlas.api.contracts.auto_review import AutoReviewRuleKind
from atlas.api.contracts.review_offers import LessonsOffer, SkillSuggestion
from atlas.api.contracts.screen_control import ScreenControlLease


class RuleBefore(BaseModel):
    """A kept Auto Review rule as it stands, before an update changes it."""

    model_config = ConfigDict(extra="forbid")

    text: str
    kind: AutoReviewRuleKind


type RuleChangeAction = Literal["add", "update", "remove"]


class RuleChange(BaseModel):
    """One Auto Review rule the user said in chat, exactly as its yes saves it: added, updated
    (from `before`) or removed, with its sentence and its list."""

    model_config = ConfigDict(extra="forbid")

    action: RuleChangeAction
    text: str = Field(description="The sentence as it is saved; a remove's, the kept rule's.")
    kind: AutoReviewRuleKind
    before: RuleBefore | None = Field(
        description="The kept rule as it stood, on an update; null otherwise."
    )


class AutoReviewBlock(BaseModel):
    """An action Auto Review blocked (or couldn't review) and Atlas asked the user to approve:
    the reviewer's reason, and the action exactly as Allow once carries it out."""

    model_config = ConfigDict(extra="forbid")

    reason: str
    rule: str | None = Field(
        description=(
            "The sentence Always allow adds to Allow automatically; null when there is "
            "none (the user's own Ask first rule blocked it, or the review failed), and "
            "the card has no Always allow."
        )
    )
    review_failed: bool = Field(
        description=(
            "The reviewer gave no verdict (its model failed or took too long, its answer wasn't "
            "a verdict, or the run had no reviewer): the user reviews it themselves."
        )
    )
    why_failed: str | None = Field(
        description=(
            "Why the reviewer gave no verdict, in the user's words (“Its model was busy.”); null "
            "when it gave one, when the run had no reviewer, or for a card kept before Atlas "
            "recorded why."
        )
    )
    app: str = Field(
        min_length=1,
        description=(
            "Where the action acts, as the card's kind line names it: HubSpot, Linear, "
            "the cloud computer; the engine always names it."
        ),
    )
    site: str | None = Field(
        default=None,
        description=(
            "The website domain the blocked action targets (e.g. stripe.com) when known; "
            "null otherwise."
        ),
    )
    lines: list[ActionLine] = Field(description="Each argument of the call, labelled in words.")


class MacAppUse(BaseModel):
    """An app on the user's Mac Atlas asks to use, on a mac_app.use card ("Let Atlas use Numbers
    on your Mac?"): Allow lets this request use it, Always allow every request until the user
    removes it in Settings."""

    model_config = ConfigDict(extra="forbid")

    app: str = Field(min_length=1, description="The app's name, as the Mac named it.")


class EmailCardBody(BaseModel):
    """The email draft on an email.send card, with the unedited draft when the user edited it."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["email.send"] = "email.send"
    email: EmailDraft
    email_before: EmailDraft | None = Field(
        default=None,
        description=(
            "An email card the user edited before it went: the email as Atlas wrote it, "
            "to see what changed."
        ),
    )


class CalendarCardBody(BaseModel):
    """The calendar change on a calendar.change card."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["calendar.change"] = "calendar.change"
    calendar: CalendarChange


type RequestCardKind = Literal["google.request", "microsoft.request"]


class RequestCardBody(BaseModel):
    """The exact request on a google.request or microsoft.request card."""

    model_config = ConfigDict(extra="forbid")

    kind: RequestCardKind
    request: ApiRequest


class SlackCardBody(BaseModel):
    """The message on a slack.send card."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["slack.send"] = "slack.send"
    slack: SlackMessage


class CrmCardBody(BaseModel):
    """The CRM change on a crm.change card."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["crm.change"] = "crm.change"
    crm: CrmChange


class NoteCardBody(BaseModel):
    """The note addition on a notes.append card."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["notes.append"] = "notes.append"
    note: NoteAddition


class TextCardBody(BaseModel):
    """The text message on an imessage.send card."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["imessage.send"] = "imessage.send"
    text_message: TextDraft


class CreditSpendCardBody(BaseModel):
    """The credit spend on a credits.spend card for a prospect list."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["credits.spend"] = "credits.spend"
    spend: CreditSpend


class AppActionCardBody(BaseModel):
    """The app action on a credits.spend card that runs one."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["credits.app_action"] = "credits.app_action"
    app_action: AppActionSpend


class CampaignCardBody(BaseModel):
    """The campaign send on an instantly.send card."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["instantly.send"] = "instantly.send"
    campaign: CampaignSend


class AppLaunchCardBody(BaseModel):
    """The app launch on an app.launch card."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["app.launch"] = "app.launch"
    app_launch: AppLaunch


class BrowserCardBody(BaseModel):
    """The page and its words on a browser.send card."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["browser.send"] = "browser.send"
    browser: BrowserSend


class FinanceCardBody(BaseModel):
    """The change on a finance.write card."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["finance.write"] = "finance.write"
    finance: FinanceChange


class PurchaseCardBody(BaseModel):
    """The purchase on a finance.buy card."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["finance.buy"] = "finance.buy"
    purchase: FinancePurchase


class RuleCardBody(BaseModel):
    """The rule change on a rule.change card."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["rule.change"] = "rule.change"
    rule: RuleChange


class SkillCardBody(BaseModel):
    """The skill suggestion on a skill.save card."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["skill.save"] = "skill.save"
    skill: SkillSuggestion


class OfferCardBody(BaseModel):
    """The Lessons offer on a lessons.offer card."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["lessons.offer"] = "lessons.offer"
    offer: LessonsOffer


class AutoReviewCardBody(BaseModel):
    """The blocked action and reason on an auto_review.action card."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["auto_review.action"] = "auto_review.action"
    auto_review: AutoReviewBlock
    resumes_voice_click: bool = Field(
        default=False,
        description="The press that proposed this click will report a fresh observation after it.",
    )
    mac_accessibility_denied: bool = Field(
        default=False,
        description="macOS denied Accessibility during this failed named voice click.",
    )


class MacAppCardBody(BaseModel):
    """The Mac app Atlas asks to use on a mac_app.use card."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["mac_app.use"] = "mac_app.use"
    mac_app: MacAppUse


class ScreenControlCardBody(BaseModel):
    """The screen-control session grant on a screen_control.lease card."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["screen_control.lease"] = "screen_control.lease"
    screen_control: ScreenControlLease


class ToolActionCardBody(BaseModel):
    """The write and recorded outcome on a tool.action card."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["tool.action"] = "tool.action"
    tool_action: ToolAction
    action_result: str | None = Field(
        default=None,
        description=(
            "The recorded result of an immutable tool-action card; never another instruction."
        ),
    )
    action_said: str | None = Field(
        default=None,
        description="What that write said it did, in the user's words, as the card shows it.",
    )


class ToolRequestCardBody(BaseModel):
    """The raw Google or Microsoft request and recorded outcome on a tool.action card."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["tool.request"] = "tool.request"
    request: ApiRequest
    action_result: str | None = Field(
        default=None,
        description=(
            "The recorded result of an immutable tool-action card; never another instruction."
        ),
    )
    action_said: str | None = Field(
        default=None,
        description="What that write said it did, in the user's words, as the card shows it.",
    )


type CardBody = Annotated[
    EmailCardBody
    | CalendarCardBody
    | RequestCardBody
    | SlackCardBody
    | CrmCardBody
    | NoteCardBody
    | TextCardBody
    | CreditSpendCardBody
    | AppActionCardBody
    | CampaignCardBody
    | AppLaunchCardBody
    | BrowserCardBody
    | FinanceCardBody
    | PurchaseCardBody
    | RuleCardBody
    | SkillCardBody
    | OfferCardBody
    | AutoReviewCardBody
    | MacAppCardBody
    | ScreenControlCardBody
    | ToolActionCardBody
    | ToolRequestCardBody,
    Field(discriminator="kind"),
]
