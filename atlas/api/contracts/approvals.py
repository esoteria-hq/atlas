"""Approval cards on the WebSocket: approval.request and approval.update, approval.decide,
approval.value (the user's own figure for a card), and
approval.picture for a browser.send card's picture of its page, or a paid purchase card's of
the checkout's confirmation."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.approval_edits import ApprovalEdits
from atlas.api.contracts.approval_email import CardFile, EmailDraft
from atlas.api.contracts.approval_money import (
    AppActionSpend,
    AppLaunch,
    CampaignSend,
    CardCharge,
    CreditSpend,
    FinanceChange,
    FinancePurchase,
    PasskeyAssertion,
)
from atlas.api.contracts.approval_quotes import SalesQuote
from atlas.api.contracts.auto_review import AutoReviewRuleKind
from atlas.api.contracts.card_outcome import CardOutcome
from atlas.api.contracts.financial import FinancialView
from atlas.api.contracts.request_keys import Keyed
from atlas.api.contracts.review_offers import LessonsOffer, SkillSuggestion
from atlas.api.contracts.worth import Book, ProductivityCategory, Worth
from atlas.card_kinds import CardKind

# The kinds of card, one closed list (`atlas.card_kinds`).
type ApprovalKind = CardKind
type CalendarAction = Literal["create", "update", "cancel", "respond"]
# Where a Slack message goes: a public or private channel, a DM with one person, or a group DM.
type SlackDestinationKind = Literal["channel", "private_channel", "dm", "group_dm"]
# pending: waiting for the user. sending: approved and being done. unknown: Atlas can't tell
# whether it went (it was cut off mid-send), and never tries again.
type ApprovalStatus = Literal["pending", "dismissed", "sending", "sent", "failed", "unknown"]

# Where a card lives: `chat` for one a chat raised, decided there and never on Approvals;
# `approvals` for one from Atlas's own work (routines, events, Subagents), from Compose or from a
# page's or a meeting's ask box.
type CardPlace = Literal["chat", "approvals"]
# do_it_myself: a website card's page is brought to the front of the cloud computer for the user
# to send there themselves; Atlas never sends it. not_now: set aside, still waiting, until 8am the
# next morning in the user's time zone (the engine works it out); dismiss removes it for good, and
# What Atlas did can bring it back (trail.bring_back). try_again: a card whose yes failed with
# nothing gone (`stuck`) runs exactly as approved once more; Dismiss on it takes it off, still
# failed. back_now: a card set aside with Not now waits for the user again at once.
# never: Never on a command for the user's computer (`never_allow`): its Execution setting
# becomes Never allow and nothing runs.
# always_allow: an Auto Review card's Always allow, which saves the reviewer's suggested rule to
# Allow automatically and runs the action; its Allow once is approve, its Deny dismiss.
# `save_draft`: an email card's Save to Drafts, which saves it to the mailbox and sends nothing.
# always_allow_next_time: on a chat's Auto Review card that expired with a rule to save (its
# `allow_next_time` "offered"), saves that rule to Allow automatically; it runs nothing and wakes
# nobody, and only a click takes it.
type ApprovalDecision = Literal[
    "approve",
    "dismiss",
    "not_now",
    "back_now",
    "do_it_myself",
    "try_again",
    "always_allow",
    "save_draft",
    "always_allow_next_time",
    "never",
]
# How the user decided: a click, or a word through Compose in Atlas's own window.
type DecisionBy = Literal["pressed", "spoken"]
type LitBy = Literal["arrival", "opened", "drafted"]
# How a card was decided: as `DecisionBy`, or by the user's typed "send it" in the chat while its
# draft card showed (it counts as pressing Send), which only the engine records.
type CardDecidedBy = Literal["pressed", "spoken", "typed"]
type CrmField = Literal["stage", "amount", "close_date", "next_step", "title", "phone", "company"]
type CrmRecordKind = Literal["deal", "person"]


class CalendarBefore(BaseModel):
    """An event as it stood when Atlas proposed changing it."""

    model_config = ConfigDict(extra="forbid")

    title: str
    start: str
    end: str
    location: str


class CalendarDayEvent(BaseModel):
    """One of the user's other events on the day an invite's meeting starts."""

    model_config = ConfigDict(extra="forbid")

    title: str
    start: str = Field(description="ISO 8601 with the offset of the card's `zone`.")
    end: str
    all_day: bool


class CalendarChange(BaseModel):
    """A calendar change exactly as it will be made; its guests are told."""

    model_config = ConfigDict(extra="forbid")

    action: CalendarAction
    title: str
    start: str = Field(description="ISO 8601 with the user's offset.")
    end: str
    attendees: list[str] = Field(description="Everyone on the event besides the user.")
    location: str
    description: str
    response: str | None = Field(
        description="respond: accepted, declined or tentative; null otherwise."
    )
    conference: bool = Field(
        default=False, description="A new event gets a call link (Meet or Teams) when it is made."
    )
    declines: bool = Field(
        default=False,
        description=(
            "A cancel of a meeting someone else organized: it declines it, telling only them."
        ),
    )
    removed: list[str] = Field(
        default_factory=list[str], description="Guests an update takes off the event, who are told."
    )
    all_day: bool = Field(
        default=False,
        description=(
            "An all-day event: its days matter, not its times (midnight UTC to midnight "
            "after its last)."
        ),
    )
    before: CalendarBefore | None = Field(
        default=None,
        description=(
            "The event as it stands, for an update to show what changes; null for a new one."
        ),
    )
    notes_cut: bool = Field(
        default=False,
        description="Its notes are only a cut preview (Outlook's), so they can't be changed.",
    )
    zone: str = Field(
        default="",
        description=(
            "The IANA zone the card's times are shown and named in: the user's time zone "
            'when Atlas proposed it; "" on a card proposed before cards named one (shown '
            "on the computer's clock)."
        ),
    )
    other_zone: str | None = Field(
        default=None,
        description=(
            "Another zone the change concerns, its times shown beside the user's: the one "
            "the time was stated in, the event's own, or the user's calendar's; null when "
            "it keeps the user's clock."
        ),
    )
    day: list[CalendarDayEvent] = Field(
        default_factory=list[CalendarDayEvent],
        description=(
            "The user's other events on the day it starts, soonest first (an invite shown "
            "with the user's day around it); empty once its start moved to another day, "
            "or where none were read."
        ),
    )


class ApiRequest(BaseModel):
    """A provider API call exactly as it will be made, shown behind the card's summary."""

    model_config = ConfigDict(extra="forbid")

    app: str = Field(
        min_length=1,
        description=(
            "The provider it goes to, as the card's kind line names it: Google or Microsoft."
        ),
    )
    method_id: str = Field(description="Such as tasks.tasks.insert.")
    http_method: str
    url: str = Field(description="With its query string.")
    body: str = Field(description="The JSON body, indented; empty when it has none.")


class SlackDestination(BaseModel):
    """The Slack conversation a message goes to."""

    model_config = ConfigDict(extra="forbid")

    channel_id: str | None = Field(
        description=(
            "Its id; null for a DM or group DM the user doesn't have yet, which Slack "
            "opens only once the user approves."
        )
    )
    label: str = Field(
        description=(
            "How it reads to the user: #acme-deal, DM with Priya Rao, or a group DM's "
            "people (Priya Rao, Sam Lee)."
        )
    )
    kind: SlackDestinationKind
    shared: bool = Field(
        description="Shared with another company: people outside the user's company read it."
    )
    members: int | None = Field(
        description="How many people are in it, the user too; null when Slack didn't say."
    )


class SlackThread(BaseModel):
    """The thread a Slack message replies in, and the message that started it."""

    model_config = ConfigDict(extra="forbid")

    thread_ts: str
    author: str = Field(
        description=(
            "Who wrote the thread's first message, and its words, cut short, as Slack shows them."
        )
    )
    preview: str


class SlackMessage(BaseModel):
    """A Slack message exactly as it will be posted, as the rep, in `workspace`."""

    model_config = ConfigDict(extra="forbid")

    workspace: str
    workspace_address: str = Field(description="Its Slack address, such as acme.slack.com.")
    destination: SlackDestination
    thread: SlackThread | None = Field(
        description="The thread it replies in; null for a new message."
    )
    text: str = Field(
        description="The words as Slack will show them: @Name for a mention, #name for a channel."
    )
    markup: str = Field(
        description=(
            "The same words exactly as Slack is sent them, in Slack's markup (<@U…> for a mention)."
        )
    )
    warnings: list[str] = Field(
        description=(
            'What the user should know before approving, such as "Shared with another company".'
        )
    )
    attached: list[CardFile] = Field(
        default_factory=list[CardFile],
        description=(
            "Each file shared with it, with its size and where it comes from, as an email card's."
        ),
    )


class CrmFieldChange(BaseModel):
    """One field of a CRM's record as the card changes it."""

    model_config = ConfigDict(extra="forbid")

    field: CrmField
    label: str = Field(description='How the field reads to the user, such as "Close date".')
    old: str = Field(
        description=(
            'What the CRM held when Atlas proposed the change ("" when empty), and the '
            "new value: a stage as the deal's pipeline names it, an amount as plain "
            "decimal text, a date year first."
        )
    )
    new: str


class CrmChange(BaseModel):
    """A change to a deal or person in the rep's CRM, exactly as its yes makes it."""

    model_config = ConfigDict(extra="forbid")

    crm: str = Field(description="The CRM, such as HubSpot.")
    kind: CrmRecordKind
    record: str = Field(
        description=(
            'The CRM\'s word for the record and its name there, such as "deal Acme pilot" '
            "(its id there when it has no name)."
        )
    )
    name: str = Field(description='The record\'s name there, such as "Acme pilot".')
    changes: list[CrmFieldChange]
    note: str | None = Field(description="A note added to the record; null when none is.")
    stages: list[str] = Field(
        description=(
            "The stages a deal's stage may be set to, in its pipeline's order; empty for a person."
        )
    )


class NoteAddition(BaseModel):
    """Words added to the end of a note others can see, exactly as they will be added, through
    Notes on the user's Mac `mac`."""

    model_config = ConfigDict(extra="forbid")

    mac: str
    title: str
    folder: str
    account: str = Field(description="The Notes account it is in, such as iCloud.")
    shared: bool | None = Field(description="Whether others can see it; null when Notes won't say.")
    text: str


class TextReply(BaseModel):
    """The newest text in the conversation a text goes into: who sent it and its words."""

    model_config = ConfigDict(extra="forbid")

    sender: str = Field(description='A phone number or email, or "me".')
    text: str


class TextDraft(BaseModel):
    """A text exactly as it will be sent from Messages on the rep's Mac `mac`.

    Its words go first, then each of its files as its own bubble."""

    model_config = ConfigDict(extra="forbid")

    mac: str
    to: str = Field(
        description=(
            "The conversation as it reads: a group's name or people, else the person's handle."
        )
    )
    group: bool
    people: list[str] = Field(
        description="Everyone it reaches besides the user, by phone number or email."
    )
    replying_to: TextReply | None = Field(
        description="The conversation's newest text; null for a new conversation."
    )
    text: str = Field(description="Empty when only files go.")
    attached: list[CardFile] = Field(
        default_factory=list[CardFile],
        description=(
            "Each file it carries, with its size and where it comes from, as an email card's."
        ),
    )


class ActionLine(BaseModel):
    """One labelled line of a tool's write, as its card reads it."""

    model_config = ConfigDict(extra="forbid")

    label: str
    value: str = Field(
        description="What it sets or what the write uses, exactly as the call holds it."
    )
    before: str | None = Field(
        default=None,
        description=(
            "What it holds now, on a line the write changes (shown before → after); null otherwise."
        ),
    )


class ToolAction(BaseModel):
    """A tool's write as its card reads it, drawn from the exact call that runs on its yes.

    How it reads is declared by its tool (`tools.action_cards`)."""

    model_config = ConfigDict(extra="forbid")

    app: str = Field(
        min_length=1,
        description=(
            "Where it acts, as the card's kind line names it: Linear, Notion, Attio; the "
            "engine always names it."
        ),
    )
    lines: list[ActionLine]


class PageField(BaseModel):
    """A text field on a web page: the label the rep sees beside it, and its words."""

    model_config = ConfigDict(extra="forbid")

    label: str
    value: str
    one_line: bool = Field(
        default=False, description="A field that holds one line (an input), edited as one."
    )


class BrowserSend(BaseModel):
    """A send on a website exactly as it will happen: the page holds these words in these fields
    when Atlas clicks `button`, and nothing is clicked if it doesn't. Its picture comes with
    approval.picture."""

    model_config = ConfigDict(extra="forbid")

    url: str
    site: str = Field(
        min_length=1,
        description=(
            "The site's name for the card's header: \"LinkedIn\", or its host when Atlas "
            "gave no name the page is on; never empty."
        ),
    )
    title: str
    button: str = Field(description="The button's words, such as Send.")
    fields: list[PageField] = Field(
        description="Every text field around the button, in page order."
    )


class AppItem(BaseModel):
    """The thing in one of the user's apps a card is about, as the engine
    read it from what the app sent, never from the model: "On ENG-412 · API key for staging"."""

    model_config = ConfigDict(extra="forbid")

    app: str = Field(description='The app as the user knows it: "Linear", "Gmail", "HubSpot".')
    title: str = Field(
        description="\"ENG-412 · API key for staging\", an email's subject, a deal's name."
    )
    state: str | None = Field(
        description=(
            'Where it stands in its app ("In Progress", "Proposal sent"); null when the '
            "app says nothing."
        )
    )
    people: list[str] = Field(description="The people on it by name (else address), at most six.")
    link: str | None = Field(
        description="Opens it in its app or the browser; null when the app gave no way to."
    )
    ref: str | None = Field(
        default=None,
        description=(
            'Its short reference in its app ("ENG-412", "storefront#12", an invoice\'s '
            "number), which the about line shows beside the app's name; null when it has "
            "none."
        ),
    )


class CardAbout(BaseModel):
    """The card's about line: where it came from, outside a chat."""

    model_config = ConfigDict(extra="forbid")

    routine: str | None = Field(
        default=None,
        description=(
            "The user's routine the work ran for, by its name: \"From your Weekly "
            'prospects routine".'
        ),
    )
    item: AppItem | None = Field(
        default=None,
        description="The app item the work came from; null for work no app item started.",
    )


class RuleBefore(BaseModel):
    """A kept Auto Review rule as it stands, before an update changes it."""

    model_config = ConfigDict(extra="forbid")

    text: str
    kind: AutoReviewRuleKind


class RuleChange(BaseModel):
    """One Auto Review rule the user said in chat, exactly as its yes saves it: added, updated
    (from `before`) or removed, with its sentence and its list."""

    model_config = ConfigDict(extra="forbid")

    action: Literal["add", "update", "remove"]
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
            "The reviewer gave no verdict (an error or a timeout): the user reviews it themselves."
        )
    )
    app: str = Field(
        min_length=1,
        description=(
            "Where the action acts, as the card's kind line names it: HubSpot, Linear, "
            "the cloud computer; the engine always names it."
        ),
    )
    lines: list[ActionLine] = Field(description="Each argument of the call, labelled in words.")


class MacAppUse(BaseModel):
    """An app on the user's Mac Atlas asks to use, on a mac_app.use card ("Let Atlas use Numbers
    on your Mac?"): Allow lets this request use it, Always allow every request until the user
    removes it in Settings."""

    model_config = ConfigDict(extra="forbid")

    app: str = Field(min_length=1, description="The app's name, as the Mac named it.")


class CardRateLimited(BaseModel):
    """A send the provider is rate limiting: who ("Gmail", "Slack") and when Atlas tries again, in
    Unix seconds ("{connector} is rate limiting, retrying in {n} s")."""

    model_config = ConfigDict(extra="forbid")
    provider: str
    retry_at: float


class FailedBefore(BaseModel):
    """When (Unix seconds) and through which connection a returned card was turned back.

    The connection needed reconnecting; the card's old yes is spent, so it
    goes only on a new one."""

    model_config = ConfigDict(extra="forbid")
    at: float
    connection_id: str


class SpokenConfirm(BaseModel):
    """The question the engine asks before an early spoken approval of this action kind."""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(max_length=60)
    wait_ms: int = 30000


class CardEnd(BaseModel):
    """When a waiting card leaves Needs you if the user does nothing, said only when the time is
    real: the moment its work set (`own`, with the work's own words) or its Open item's deadline
    (`deadline`); never the end of the working day every card has."""

    model_config = ConfigDict(extra="forbid")
    at: float
    why: str
    by: Literal["own", "deadline"]


class ApprovalCard(BaseModel):
    """Something Atlas wants to do that waits for the rep's yes, or what became of it."""

    financial: FinancialView | None = None
    model_config = ConfigDict(extra="forbid")

    id: str
    session_id: str
    content_revision: int = Field(default=1, ge=1)
    state_revision: int = Field(default=1, ge=1)
    review_problem: str | None = Field(
        default=None,
        description="Retained content whose task/source authority requires a fresh proposal.",
    )
    execution_id: str | None = Field(
        default=None,
        description=(
            "The communication that owns this review, even while postponed or hidden. "
            "Null for chat."
        ),
    )
    own_work: bool = Field(
        default=False,
        description=(
            "Proposed by work Atlas started itself (`ExecutionCard.own_work`): Dismiss "
            "asks why and Stop bringing these is offered. False for a chat's card and one "
            "of work the user asked for."
        ),
    )
    ends: CardEnd | None = Field(
        default=None,
        description=(
            "When it leaves Needs you if the user does nothing, from its work's card; "
            "null while it isn't waiting, or when only the end of the working day ends "
            "it."
        ),
    )
    place: CardPlace = "approvals"
    kind: ApprovalKind
    account: str = Field(
        description="The user's account it acts in; the website's host on a browser.send card."
    )
    summary: str = Field(
        description='One line in plain words, such as "Email to priya@acme.com: Contract".'
    )
    heading: str = Field(
        default="",
        description=(
            "Its first line, which the user reads before anything else: what it does and "
            "why, as Atlas wrote it and the engine checked it, else what it does from its "
            "own fields. A card holding one action asks instead, naming the app and the "
            'change ("Allow Atlas to update Acme pilot in HubSpot?"), its summary the '
            "line under it."
        ),
    )
    row_title: str = ""
    row_detail: str | None = None
    stopped_on: str | None = None
    failed_before: FailedBefore | None = Field(
        default=None,
        description="Set on a waiting card whose send its connection turned back; null otherwise.",
    )
    acts_from: str | None = Field(
        default=None,
        description=(
            "The account it acts in, named only when it isn't the obvious one: the user "
            "has more than one account it could act in. Null otherwise, and on a card "
            "whose body names it (a send on a website, a campaign's sending accounts, a "
            "money app, a purchase, a request)."
        ),
    )
    status: ApprovalStatus
    edited: bool = Field(
        description=(
            "The user changed it before approving; never a Quote card, which takes no edits."
        )
    )
    problem: str | None = Field(
        description="Why it failed, or why Atlas can't tell whether it went; null otherwise."
    )
    link: str | None = Field(
        description=(
            "Where the user sees what it did in its own app once it went, wherever the "
            "provider gives a way there: the sent email in its thread, the calendar "
            "event, the Slack message, the CRM record, the item a tool's write made (a "
            "Linear issue, a Notion page, a GitHub pull request); null before it goes and "
            "when the provider gives none."
        )
    )
    link_app: str | None = Field(
        default=None,
        description=(
            'The app `link` opens in, for its "Open in …" key: Gmail, Outlook, Google '
            "Calendar, Slack, HubSpot, Linear; null with no link."
        ),
    )
    email: EmailDraft | None = Field(description="The email, on an email.send card.")
    calendar: CalendarChange | None = Field(description="The change, on a calendar.change card.")
    request: ApiRequest | None = Field(
        description=(
            "The exact request, on a google.request or microsoft.request card, or a "
            "tool.action card running a raw Google or Microsoft request."
        )
    )
    slack: SlackMessage | None = Field(description="The message, on a slack.send card.")
    crm: CrmChange | None = Field(description="The change, on a crm.change card.")
    note: NoteAddition | None = Field(description="The words added, on a notes.append card.")
    text_message: TextDraft | None = Field(description="The text, on an imessage.send card.")
    spend: CreditSpend | None = Field(
        description="The spend, on a credits.spend card that spends on a prospect list."
    )
    app_action: AppActionSpend | None = Field(
        description="The app action, on a credits.spend card that runs one."
    )
    campaign: CampaignSend | None = Field(description="The campaign, on an instantly.send card.")
    app_launch: AppLaunch | None = Field(description="The launch, on an app.launch card.")
    browser: BrowserSend | None = Field(
        description="The page and its words, on a browser.send card."
    )
    finance: FinanceChange | None = Field(description="The change, on a finance.write card.")
    purchase: FinancePurchase | None = Field(description="The purchase, on a finance.buy card.")
    quote: SalesQuote | None = Field(
        default=None, description="The Sales quote, on a sales.quote card (a Quote card)."
    )
    rule: RuleChange | None = Field(
        default=None, description='The rule change, on a rule.change card (an "Add rule?" card).'
    )
    skill: SkillSuggestion | None = Field(
        default=None, description='The skill a "Save as a skill?" card offers (a skill.save card).'
    )
    offer: LessonsOffer | None = Field(
        default=None,
        description="The change a Lessons offer puts to the user (a lessons.offer card).",
    )
    auto_review: AutoReviewBlock | None = Field(
        default=None,
        description=(
            "The blocked action and why, on an auto_review.action card (an Auto Review card)."
        ),
    )
    mac_app: MacAppUse | None = Field(
        default=None,
        description="The app Atlas asks to use, on a mac_app.use card (an app permission card).",
    )
    auto_review_reason: str | None = Field(
        default=None,
        description=(
            "Why Auto Review didn't let it go at once, on a card reaching people that a "
            "block brought the user instead (an email or Slack message Atlas meant to "
            "send now, an invitation, a comment, a website send); null on every other "
            "card."
        ),
    )
    paused_by_rule: str | None = Field(
        default=None,
        description=(
            "The user's Ask first rule, as saved, that paused this card's action (its "
            '"Paused by your Ask first rule"), on an Auto Review card or a card a block '
            "kept waiting; null otherwise."
        ),
    )
    draft_mode: Literal["draft", "send"] | None = Field(
        default=None,
        description=(
            'The mode on an email or Slack draft card: "draft" while that account\'s sends '
            "wait on their draft card, which offers Send without a draft from now on "
            '(`approval.drafts_off`); "send" once the user chose it. Null on every other '
            "card, and on one with no account."
        ),
    )
    draft_rule: str | None = Field(
        default=None,
        description=(
            'While `draft_mode` is "draft": the Allow automatically rule the menu offers '
            "beside it, for exactly this card's recipients (\"Send emails from "
            'user@acme.com to sam@acme.com without a draft card"), saved only by the '
            "user's click (`approval.save_send_rule`); null on every other card, and on "
            "one reaching no one it can name or more people than the floor lets go."
        ),
    )
    draft_rule_saved: bool = Field(
        default=False,
        description="Whether that rule is in the user's Allow automatically list now.",
    )
    draft_rule_outcome: Literal["on_send", "added", "not_sent", "not_saved"] | None = Field(
        default=None,
        description=(
            "The rule a Send carried (Allow these recipients, `allow_recipients`): "
            '"on_send" while that send goes, "added" once it went and the rule is in '
            'Allow automatically, "not_sent" when the send didn\'t go (failed, or Atlas '
            'can\'t tell) and the rule was dropped, "not_saved" when it went but Allow '
            "automatically had no room. Null when the Send carried none."
        ),
    )
    allowed_recipient_outcome: Literal["on_send", "added", "not_sent"] | None = Field(
        default=None,
        description=(
            'On a text card, the person its Always allow carried: "on_send" while the '
            'text goes, "added" once it went and they are an allowed recipient, '
            '"not_sent" when it didn\'t go and they were dropped. Null when the user '
            "didn't press Always allow."
        ),
    )
    value: Worth | None = Field(
        default=None,
        description=(
            "What it is worth: the open deal of someone it reaches, worked out by the "
            "engine when it was proposed; null for a card that reaches nobody on an open "
            "deal (an answer) or a spend."
        ),
    )
    category: ProductivityCategory = Field(
        default="answer",
        description=(
            "Grow, Save or Answer under its content, with its reason: Atlas's for its own "
            "work's cards; a card the user made in chat is in its deal's book, else an "
            "Answer."
        ),
    )
    category_reason: str = ""
    about: CardAbout | None = Field(
        default=None,
        description=(
            "Where it came from, outside a chat: the user's routine or the app item its "
            "work started from, its own whatever becomes of the work's other cards. Null "
            "for a card made in a chat, where the user's message is the context."
        ),
    )
    proposed_at: float = Field(description="When Atlas proposed it, in seconds since the epoch.")
    decided_at: float | None = Field(
        default=None,
        description=(
            "When it was decided, in seconds since the epoch: for a send, when the user's "
            "yes sent it on its way. This is approval time, never provider-confirmation "
            "time. Null while it waits."
        ),
    )
    decided_by: CardDecidedBy | None = Field(
        default=None,
        description=(
            "Null means Atlas withdrew it; otherwise the user clicked, spoke or typed the decision."
        ),
    )
    set_aside_until: float | None = Field(
        default=None,
        description=(
            "Set aside by the user's Not now until this moment, when it is back on "
            "Approvals and Home and told again; null while it isn't. It still waits for "
            "the user's yes."
        ),
    )
    stuck: bool = Field(
        default=False,
        description=(
            "Its yes failed with nothing gone and the user hasn't dismissed it: it stays "
            "in front of them as a stuck card, with Try again and Dismiss."
        ),
    )
    checking: bool = Field(
        default=False,
        description=(
            "Atlas is checking whether it went, in Sent or on the calendar, by its card "
            "stamp: one whose outcome is unknown (its `problem` is null meanwhile), or "
            "one tried again (`sending`) that waits until its last try could no longer "
            "land. Nobody is asked about it while this holds."
        ),
    )
    changed_in_revision: list[str] = Field(
        default_factory=list[str],
        description=(
            'The fields this version changed from the one before it, its "Changed in this '
            "revision\": after a change in words, or Atlas's newer draft in place of one "
            'still waiting. Its kind\'s field names ("subject", "body", "start"); empty '
            "for a first version."
        ),
    )
    rate_limited: CardRateLimited | None = Field(
        default=None,
        description=(
            "Its send is waiting out the provider's rate limit before Atlas tries again; "
            "null otherwise."
        ),
    )
    click_only: bool = Field(
        description=(
            "Only a click approves it, never a spoken word: it spends money or credits (a "
            "Sales quote's Pay and start among them), changes a money app, buys, or "
            "changes an Auto Review rule. The engine decides; the app only reads it."
        )
    )
    spoken_confirm: SpokenConfirm | None = Field(
        default=None,
        description=(
            "Set while a spoken yes on this card asks first: it is not click-only and its "
            "kind has fewer than three confirmed spoken yeses. The engine still decides "
            "on the yes itself."
        ),
    )
    charge: CardCharge | None = Field(
        default=None,
        description=(
            "What it pays (shop, exact amount, payment method) when it spends money or "
            "credits: its Approve then also needs the user's passkey (`passkey.begin`). "
            "Null for every other card."
        ),
    )
    yes_word: str = Field(
        description=(
            "What its yes does, on its key, in Compose, in the spoken hint and in the "
            "countdown: Send, Book, Update, Cancel meeting, Accept, Add to note, Spend "
            "credits, Launch, Buy, Run, or the word a tool's write declares (Comment, "
            "Create issue). The engine names it."
        )
    )
    yes_key: str | None = Field(
        default=None,
        description=(
            "The words on its yes key where they say more than the yes word: a message "
            'names who it reaches ("Send to Sam", "Send to Sam and 2 others"). Null: the '
            "key says the yes word. Never spoken: saying the yes word still approves it."
        ),
    )
    always_allow: bool = Field(
        default=False,
        description=(
            "The words on its no: Dismiss, or Deny on a card that only allows or refuses "
            "one call (a routine change from a run someone else's message started: Allow "
            "once or Deny). Whether Always allow can be pressed on a card holding one "
            "action (an Auto Review card with a rule to save, or an action off the floor "
            "its level held); never on the floor or money."
        ),
    )
    never_allow: bool = Field(
        default=False,
        description=(
            "Whether Never can be pressed: a command for the user's computer, whose Never "
            "sets that computer's Execution setting to Never allow and runs nothing."
        ),
    )
    always_allowed: bool = Field(
        default=False,
        description=(
            'A held action the user decided with Always allow (its card reads "Always '
            'allowed"), not once.'
        ),
    )
    allow_next_time: Literal["offered", "saved"] | None = Field(
        default=None,
        description=(
            'On a chat\'s Auto Review card that expired with a rule to save: "offered" '
            "while its Always allow next time can save that rule "
            '(`always_allow_next_time`), "saved" once the rule is in Allow automatically. '
            "Null on every other card."
        ),
    )
    risk: str | None = Field(
        default=None,
        description=(
            "What to know before allowing a held action (its risk line, the caption under "
            'the card), by what keeps it on the floor: "This can\'t be undone." for a '
            'delete, "This changes who can see your files" for an access change; null '
            "when nothing stands out."
        ),
    )
    no_word: str = "Dismiss"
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
    tool_action: ToolAction | None = Field(
        default=None,
        description=(
            "The write, on a tool.action card (a raw Google or Microsoft request's shows "
            "`request`)."
        ),
    )
    result_id: str | None = None
    provider_accepted: str | None = Field(
        default=None,
        description="This provider accepted a messaging request; delivery has not been verified.",
    )
    email_before: EmailDraft | None = Field(
        default=None,
        description=(
            "An email card the user edited before it went: the email as Atlas wrote it, "
            "to see what changed."
        ),
    )
    outcome: CardOutcome | None = Field(
        default=None,
        description=(
            "What became of it, decided by the engine: its state, its pill's and settled "
            "line's words and the reason behind them. On every card this engine sends; "
            "null from an older engine."
        ),
    )
    group: str | None = Field(
        default=None,
        description=(
            "Its card group: the cards sharing this value (the same kind of action, in "
            "the same account, from the same chat or piece of work) show as one card "
            "whose Allow all or Send all decides them together (`approval.decide_all`). "
            "Null on a card that keeps a card of its own: one the floor keeps, money and "
            "credits, a click-only card."
        ),
    )


class ApprovalRequestPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    card: ApprovalCard


class ApprovalUpdatePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    card: ApprovalCard


class ApprovalListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    set_aside: bool = Field(
        default=False,
        description=(
            "Only the cards the user set aside with Not now, for Approvals' Set aside list."
        ),
    )
    include_recent: bool = Field(
        default=False,
        description="Also retain in-progress actions and recent receipts on Approvals.",
    )


class ApprovalListResult(BaseModel):
    """Every card waiting for the rep's decision, from any session, newest first."""

    model_config = ConfigDict(extra="forbid")

    cards: list[ApprovalCard]


class ApprovalDecideParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approval_id: str
    expected_revision: int = Field(
        default=1,
        ge=1,
        description="Older clients may approve only the original unchanged proposal.",
    )
    decision: ApprovalDecision
    decision_id: str | None = Field(default=None, min_length=1, max_length=128)
    edits: ApprovalEdits | None = Field(
        default=None,
        description="Only with approve: the fields of the card's kind the user changed.",
    )
    allow_recipients: bool = Field(
        default=False,
        description=(
            "Only with a pressed approve on an email or Slack draft card that offers "
            "`draft_rule`: the user chose Allow these recipients, saved to Allow "
            "automatically once this send went and dropped if it didn't "
            "(`draft_rule_outcome`). Refused, changing nothing, on any other card, by "
            "voice, or when Allow automatically is full."
        ),
    )
    by: DecisionBy = Field(
        default="pressed",
        description=(
            "A spoken approve on a click-only card is refused (needs a click) and changes nothing."
        ),
    )
    lit: LitBy | None = Field(
        default=None,
        description=(
            "A spoken yes or dismiss: why the desktop says this card is lit (on arrival, "
            "opened by the user, or just drafted by this Compose press). Read only when "
            "`by` is spoken."
        ),
    )
    confirm_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=128,
        description=(
            "A spoken yes: the confirm id of the question the engine asked "
            "(NEEDS_A_CONFIRM's data)."
        ),
    )
    passkey: PasskeyAssertion | None = Field(
        default=None,
        description=(
            "Only with approve or try_again on a card with a `charge`, which without it "
            "is refused (NEEDS_A_PASSKEY) and changes nothing."
        ),
    )


class ApprovalDecideResult(BaseModel):
    """The card as the decision left it: dismissed, or sending (its outcome follows as an
    approval.update)."""

    model_config = ConfigDict(extra="forbid")

    card: ApprovalCard


class ApprovalValueParams(Keyed):
    """The rep's own figure for a card ("it's worth 30k"), in place of Atlas's."""

    model_config = ConfigDict(extra="forbid")

    approval_id: str
    amount_cents: int | None = Field(
        gt=0,
        description=(
            "Whole cents (or the currency's minor unit); null forgets the user's figure, "
            "so Atlas's is the card's again."
        ),
    )
    currency: str | None = Field(
        default=None,
        pattern=r"^[A-Za-z]{3}$",
        description=(
            "ISO 4217, such as USD; null for the card's figure's currency (its deal's), "
            "else refused asking which: never assumed."
        ),
    )
    book: Book | None = Field(
        default=None, description="Null for Atlas's figure's book, else grow."
    )


class ApprovalValueResult(BaseModel):
    """The card with its worth as it now reads: the rep's figure, by "rep", or Atlas's again."""

    model_config = ConfigDict(extra="forbid")

    card: ApprovalCard


class ApprovalPictureParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approval_id: str


class ApprovalPictureResult(BaseModel):
    """A browser.send card's picture of the page Atlas filled, taken when it parked it; a paid
    purchase card's of the checkout once paid."""

    model_config = ConfigDict(extra="forbid")

    jpeg: str = Field(description="A JPEG, base64.")
