"""Approval cards on the WebSocket: approval.request and approval.update, approval.decide,
approval.value (the rep's own figure for a card), and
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
from atlas.work_areas import WorkArea

# The kinds of card, one closed list (`atlas.card_kinds`).
type ApprovalKind = CardKind
type CalendarAction = Literal["create", "update", "cancel", "respond"]
# Where a Slack message goes: a public or private channel, a DM with one person, or a group DM.
type SlackDestinationKind = Literal["channel", "private_channel", "dm", "group_dm"]
# pending: waiting for the rep. sending: approved and being done. unknown: Atlas can't tell
# whether it went (it was cut off mid-send), and never tries again.
type ApprovalStatus = Literal["pending", "dismissed", "sending", "sent", "failed", "unknown"]

# Where a card lives: `chat` for one a chat raised, decided there and never on Approvals;
# `approvals` for one from Atlas's own work (routines, events, Subagents), from Compose or from a
# page's or a meeting's ask box.
type CardPlace = Literal["chat", "approvals"]
# do_it_myself: a website card's page is brought to the front of the cloud computer for the rep
# to send there themselves; Atlas never sends it. not_now: set aside, still waiting, until 8am the
# next morning in the rep's time zone (the engine works it out); dismiss removes it for good, and
# What Atlas did can bring it back (trail.bring_back). try_again: a card whose yes failed with
# nothing gone (`stuck`) runs exactly as approved once more; Dismiss on it takes it off, still
# failed. back_now: a card set aside with Not now waits for the rep again at once.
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
# How the rep decided: a click, or a word through Compose in Atlas's own window.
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
    # ISO 8601 with the offset of the card's `zone`.
    start: str
    end: str
    all_day: bool


class CalendarChange(BaseModel):
    """A calendar change exactly as it will be made; its guests are told."""

    model_config = ConfigDict(extra="forbid")

    action: CalendarAction
    title: str
    # ISO 8601 with the rep's offset.
    start: str
    end: str
    # Everyone on the event besides the rep.
    attendees: list[str]
    location: str
    description: str
    # respond: accepted, declined or tentative; null otherwise.
    response: str | None
    # A new event gets a call link (Meet or Teams) when it is made.
    conference: bool = False
    # A cancel of a meeting someone else organized: it declines it, telling only them.
    declines: bool = False
    # Guests an update takes off the event, who are told.
    removed: list[str] = Field(default_factory=list[str])
    # An all-day event: its days matter, not its times (midnight UTC to midnight after its last).
    all_day: bool = False
    # The event as it stands, for an update to show what changes; null for a new one.
    before: CalendarBefore | None = None
    # Its notes are only a cut preview (Outlook's), so they can't be changed.
    notes_cut: bool = False
    # The IANA zone the card's times are shown and named in: the user's time zone when Atlas
    # proposed it; "" on a card proposed before cards named one (shown on the computer's clock).
    zone: str = ""
    # Another zone the change concerns, its times shown beside the user's: the one the time was
    # stated in, the event's own, or the user's calendar's; null when it keeps the user's clock.
    other_zone: str | None = None
    # The user's other events on the day it starts, soonest first (an invite shown with the
    # user's day around it); empty once its start moved to another day, or where none were read.
    day: list[CalendarDayEvent] = Field(default_factory=list[CalendarDayEvent])


class ApiRequest(BaseModel):
    """A provider API call exactly as it will be made, shown behind the card's summary."""

    model_config = ConfigDict(extra="forbid")

    # The provider it goes to, as the card's kind line names it: Google or Microsoft.
    app: str = Field(min_length=1)
    # Such as tasks.tasks.insert.
    method_id: str
    http_method: str
    # With its query string.
    url: str
    # The JSON body, indented; empty when it has none.
    body: str


class SlackDestination(BaseModel):
    """The Slack conversation a message goes to."""

    model_config = ConfigDict(extra="forbid")

    # Its id; null for a DM or group DM the rep doesn't have yet, which Slack opens only once
    # the rep approves.
    channel_id: str | None
    # How it reads to the rep: #acme-deal, DM with Priya Rao, or a group DM's people (Priya
    # Rao, Sam Lee).
    label: str
    kind: SlackDestinationKind
    # Shared with another company: people outside the rep's company read it.
    shared: bool
    # How many people are in it, the rep too; null when Slack didn't say.
    members: int | None


class SlackThread(BaseModel):
    """The thread a Slack message replies in, and the message that started it."""

    model_config = ConfigDict(extra="forbid")

    thread_ts: str
    # Who wrote the thread's first message, and its words, cut short, as Slack shows them.
    author: str
    preview: str


class SlackMessage(BaseModel):
    """A Slack message exactly as it will be posted, as the rep, in `workspace`."""

    model_config = ConfigDict(extra="forbid")

    workspace: str
    # Its Slack address, such as acme.slack.com.
    workspace_address: str
    destination: SlackDestination
    # The thread it replies in; null for a new message.
    thread: SlackThread | None
    # The words as Slack will show them: @Name for a mention, #name for a channel.
    text: str
    # The same words exactly as Slack is sent them, in Slack's markup (<@U…> for a mention).
    markup: str
    # What the rep should know before approving, such as "Shared with another company".
    warnings: list[str]
    # Each file shared with it, with its size and where it comes from, as an email card's.
    attached: list[CardFile] = Field(default_factory=list[CardFile])


class CrmFieldChange(BaseModel):
    """One field of a CRM's record as the card changes it."""

    model_config = ConfigDict(extra="forbid")

    field: CrmField
    # How the field reads to the rep, such as "Close date".
    label: str
    # What the CRM held when Atlas proposed the change ("" when empty), and the new value: a
    # stage as the deal's pipeline names it, an amount as plain decimal text, a date year first.
    old: str
    new: str


class CrmChange(BaseModel):
    """A change to a deal or person in the rep's CRM, exactly as its yes makes it."""

    model_config = ConfigDict(extra="forbid")

    # The CRM, such as HubSpot.
    crm: str
    kind: CrmRecordKind
    # The CRM's word for the record and its name there, such as "deal Acme pilot" (its id there
    # when it has no name).
    record: str
    # The record's name there, such as "Acme pilot".
    name: str
    changes: list[CrmFieldChange]
    # A note added to the record; null when none is.
    note: str | None
    # The stages a deal's stage may be set to, in its pipeline's order; empty for a person.
    stages: list[str]


class NoteAddition(BaseModel):
    """Words added to the end of a note others can see, exactly as they will be added, through
    Notes on the rep's Mac `mac`."""

    model_config = ConfigDict(extra="forbid")

    mac: str
    title: str
    folder: str
    # The Notes account it is in, such as iCloud.
    account: str
    # Whether others can see it; null when Notes won't say.
    shared: bool | None
    text: str


class TextReply(BaseModel):
    """The newest text in the conversation a text goes into: who sent it and its words."""

    model_config = ConfigDict(extra="forbid")

    # A phone number or email, or "me".
    sender: str
    text: str


class TextDraft(BaseModel):
    """A text exactly as it will be sent from Messages on the rep's Mac `mac`.

    Its words go first, then each of its files as its own bubble."""

    model_config = ConfigDict(extra="forbid")

    mac: str
    # The conversation as it reads: a group's name or people, else the person's handle.
    to: str
    group: bool
    # Everyone it reaches besides the rep, by phone number or email.
    people: list[str]
    # The conversation's newest text; null for a new conversation.
    replying_to: TextReply | None
    # Empty when only files go.
    text: str
    # Each file it carries, with its size and where it comes from, as an email card's.
    attached: list[CardFile] = Field(default_factory=list[CardFile])


class ActionLine(BaseModel):
    """One labelled line of a tool's write, as its card reads it."""

    model_config = ConfigDict(extra="forbid")

    label: str
    # What it sets or what the write uses, exactly as the call holds it.
    value: str
    # What it holds now, on a line the write changes (shown before → after); null otherwise.
    before: str | None = None


class ToolAction(BaseModel):
    """A tool's write as its card reads it, drawn from the exact call that runs on its yes.

    How it reads is declared by its tool (`tools.action_cards`)."""

    model_config = ConfigDict(extra="forbid")

    # Where it acts, as the card's kind line names it: Linear, Notion, Attio; the engine always
    # names it.
    app: str = Field(min_length=1)
    lines: list[ActionLine]


class PageField(BaseModel):
    """A text field on a web page: the label the rep sees beside it, and its words."""

    model_config = ConfigDict(extra="forbid")

    label: str
    value: str
    # A field that holds one line (an input), edited as one.
    one_line: bool = False


class BrowserSend(BaseModel):
    """A send on a website exactly as it will happen: the page holds these words in these fields
    when Atlas clicks `button`, and nothing is clicked if it doesn't. Its picture comes with
    approval.picture."""

    model_config = ConfigDict(extra="forbid")

    url: str
    # The site's name for the card's header: "LinkedIn", or its host when Atlas gave no name the
    # page is on; never empty.
    site: str = Field(min_length=1)
    title: str
    # The button's words, such as Send.
    button: str
    # Every text field around the button, in page order.
    fields: list[PageField]


class AppItem(BaseModel):
    """The thing in one of the user's apps a card is about, as the engine
    read it from what the app sent, never from the model: "On ENG-412 · API key for staging"."""

    model_config = ConfigDict(extra="forbid")

    # The app as the rep knows it: "Linear", "Gmail", "HubSpot".
    app: str
    # "ENG-412 · API key for staging", an email's subject, a deal's name.
    title: str
    # Where it stands in its app ("In Progress", "Proposal sent"); null when the app says nothing.
    state: str | None
    # The people on it by name (else address), at most six.
    people: list[str]
    # Opens it in its app or the browser; null when the app gave no way to.
    link: str | None
    # Its short reference in its app ("ENG-412", "storefront#12", an invoice's number), which the
    # about line shows beside the app's name; null when it has none.
    ref: str | None = None


class CardAbout(BaseModel):
    """The card's about line: where it came from, outside a chat."""

    model_config = ConfigDict(extra="forbid")

    # The rep's routine the work ran for, by its name: "From your Weekly prospects routine".
    routine: str | None = None
    # The app item the work came from; null for work no app item started.
    item: AppItem | None = None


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
    # The sentence as it is saved; a remove's, the kept rule's.
    text: str
    kind: AutoReviewRuleKind
    # The kept rule as it stood, on an update; null otherwise.
    before: RuleBefore | None


class AutoReviewBlock(BaseModel):
    """An action Auto Review blocked (or couldn't review) and Atlas asked the user to approve:
    the reviewer's reason, and the action exactly as Allow once carries it out."""

    model_config = ConfigDict(extra="forbid")

    reason: str
    # The sentence Always allow adds to Allow automatically; null when there is none (the user's
    # own Ask first rule blocked it, or the review failed), and the card has no Always allow.
    rule: str | None
    # The reviewer gave no verdict (an error or a timeout): the user reviews it themselves.
    review_failed: bool
    # Where the action acts, as the card's kind line names it: HubSpot, Linear, the cloud
    # computer; the engine always names it.
    app: str = Field(min_length=1)
    # Each argument of the call, labelled in words.
    lines: list[ActionLine]


class MacAppUse(BaseModel):
    """An app on the user's Mac Atlas asks to use, on a mac_app.use card ("Let Atlas use Numbers
    on your Mac?"): Allow lets this request use it, Always allow every request until the user
    removes it in Settings."""

    model_config = ConfigDict(extra="forbid")

    # The app's name, as the Mac named it.
    app: str = Field(min_length=1)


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


type CardEndBy = Literal["own", "deadline"]


class CardEnd(BaseModel):
    """When a waiting card leaves Needs you if the user does nothing, said only when the time is
    real: the moment its work set (`own`, with the work's own words) or its Open item's deadline
    (`deadline`); never the end of the working day every card has (V62: time left shows
    only on an offer with a real limit)."""

    model_config = ConfigDict(extra="forbid")
    at: float
    why: str
    by: CardEndBy


type DraftMode = Literal["draft", "send"]
type DraftRuleOutcome = Literal["on_send", "added", "not_sent", "not_saved"]
type AllowedRecipientOutcome = Literal["on_send", "added", "not_sent"]
type AllowNextTimeState = Literal["offered", "saved"]


class ApprovalCard(BaseModel):
    """Something Atlas wants to do that waits for the rep's yes, or what became of it."""

    financial: FinancialView | None = None
    model_config = ConfigDict(extra="forbid")

    id: str
    session_id: str
    # Its work area: the one its own rules gave it when it was made, else its chat's; null for
    # none.
    area: WorkArea | None = None
    content_revision: int = Field(default=1, ge=1)
    state_revision: int = Field(default=1, ge=1)
    # Retained content whose task/source authority requires a fresh proposal.
    review_problem: str | None = None
    # The communication that owns this review, even while postponed or hidden. Null for chat.
    execution_id: str | None = None
    # Proposed by work Atlas started itself (`ExecutionCard.own_work`): Dismiss asks why and Stop
    # bringing these is offered. False for a chat's card and one of work the user asked for.
    own_work: bool = False
    # When it leaves Needs you if the user does nothing, from its work's card; null while it
    # isn't waiting, or when only the end of the working day ends it.
    ends: CardEnd | None = None
    place: CardPlace = "approvals"
    kind: ApprovalKind
    # The rep's account it acts in; the website's host on a browser.send card.
    account: str
    # One line in plain words, such as "Email to priya@acme.com: Contract".
    summary: str
    # Its first line, which the rep reads before anything else: what it does and why, as Atlas
    # wrote it and the engine checked it, else what it does from its own fields. A card holding
    # one action asks instead, naming the app and the change ("Allow Atlas to update Acme pilot
    # in HubSpot?"), its summary the line under it.
    heading: str = ""
    row_title: str = ""
    row_detail: str | None = None
    stopped_on: str | None = None
    # Set on a waiting card whose send its connection turned back; null otherwise.
    failed_before: FailedBefore | None = None
    # The account it acts in, named only when it isn't the obvious one: the rep has more than one
    # account it could act in. Null otherwise, and on a card whose body names it (a send on a
    # website, a campaign's sending accounts, a money app, a purchase, a request).
    acts_from: str | None = None
    status: ApprovalStatus
    # The rep changed it before approving; never a Quote card, which takes no edits.
    edited: bool
    # Why it failed, or why Atlas can't tell whether it went; null otherwise.
    problem: str | None
    # Where the rep sees what it did in its own app once it went, wherever the provider gives a way
    # there: the sent email in its thread, the calendar event, the Slack message, the CRM record,
    # the item a tool's write made (a Linear issue, a Notion page, a GitHub pull request); null
    # before it goes and when the provider gives none.
    link: str | None
    # The app `link` opens in, for its "Open in …" key: Gmail, Outlook, Google Calendar, Slack,
    # HubSpot, Linear; null with no link.
    link_app: str | None = None
    # The email, on an email.send card.
    email: EmailDraft | None
    # The change, on a calendar.change card.
    calendar: CalendarChange | None
    # The exact request, on a google.request or microsoft.request card, or a tool.action card
    # running a raw Google or Microsoft request.
    request: ApiRequest | None
    # The message, on a slack.send card.
    slack: SlackMessage | None
    # The change, on a crm.change card.
    crm: CrmChange | None
    # The words added, on a notes.append card.
    note: NoteAddition | None
    # The text, on an imessage.send card.
    text_message: TextDraft | None
    # The spend, on a credits.spend card that spends on a prospect list.
    spend: CreditSpend | None
    # The app action, on a credits.spend card that runs one.
    app_action: AppActionSpend | None
    # The campaign, on an instantly.send card.
    campaign: CampaignSend | None
    # The launch, on an app.launch card.
    app_launch: AppLaunch | None
    # The page and its words, on a browser.send card.
    browser: BrowserSend | None
    # The change, on a finance.write card.
    finance: FinanceChange | None
    # The purchase, on a finance.buy card.
    purchase: FinancePurchase | None
    # The Sales quote, on a sales.quote card (a Quote card).
    quote: SalesQuote | None = None
    # The rule change, on a rule.change card (an "Add rule?" card).
    rule: RuleChange | None = None
    # The skill a "Save as a skill?" card offers (a skill.save card).
    skill: SkillSuggestion | None = None
    # The change a Lessons offer puts to the user (a lessons.offer card).
    offer: LessonsOffer | None = None
    # The blocked action and why, on an auto_review.action card (an Auto Review card).
    auto_review: AutoReviewBlock | None = None
    # The app Atlas asks to use, on a mac_app.use card (an app permission card).
    mac_app: MacAppUse | None = None
    # Why Auto Review didn't let it go at once, on a card reaching people that a block brought the
    # user instead (an email or Slack message Atlas meant to send now, an invitation, a comment, a
    # website send); null on every other card.
    auto_review_reason: str | None = None
    # The user's Ask first rule, as saved, that paused this card's action (its "Paused by your
    # Ask first rule"), on an Auto Review card or a card a block kept waiting; null otherwise.
    paused_by_rule: str | None = None
    # The mode on an email or Slack draft card: "draft" while that account's sends wait on
    # their draft card, which offers Send without a draft from now on (`approval.drafts_off`);
    # "send" once the user chose it. Null on every other card, and on one with no account.
    draft_mode: DraftMode | None = None
    # While `draft_mode` is "draft": the Allow automatically rule the menu offers beside it, for
    # exactly this card's recipients ("Send emails from rep@acme.com to sam@acme.com without a
    # draft card"), saved only by the user's click (`approval.save_send_rule`); null on every
    # other card, and on one reaching no one it can name or more people than the floor lets go.
    draft_rule: str | None = None
    # Whether that rule is in the user's Allow automatically list now.
    draft_rule_saved: bool = False
    # The rule a Send carried (Allow these recipients, `allow_recipients`): "on_send" while that
    # send goes, "added" once it went and the rule is in Allow automatically, "not_sent" when the
    # send didn't go (failed, or Atlas can't tell) and the rule was dropped, "not_saved" when it
    # went but Allow automatically had no room. Null when the Send carried none.
    draft_rule_outcome: DraftRuleOutcome | None = None
    # On a text card, the person its Always allow carried: "on_send" while the text goes, "added"
    # once it went and they are an allowed recipient, "not_sent" when it didn't go and they were
    # dropped. Null when the user didn't press Always allow.
    allowed_recipient_outcome: AllowedRecipientOutcome | None = None
    # What it is worth: the open deal of someone it reaches, worked out by the engine when it was
    # proposed; null for a card that reaches nobody on an open deal (an answer) or a spend.
    value: Worth | None = None
    # Grow, Save or Answer under its content, with its reason: Atlas's for its own work's cards;
    # a card the rep made in chat is in its deal's book, else an Answer.
    category: ProductivityCategory = "answer"
    category_reason: str = ""
    # Where it came from, outside a chat: the rep's routine or the app item its work started from,
    # its own whatever becomes of the work's other cards. Null for a card made in a chat, where the
    # rep's message is the context.
    about: CardAbout | None = None
    # When Atlas proposed it, in seconds since the epoch.
    proposed_at: float
    # When it was decided, in seconds since the epoch: for a send, when the user's yes sent it on
    # its way. This is approval time, never provider-confirmation time. Null while it waits.
    decided_at: float | None = None
    # Null means Atlas withdrew it; otherwise the user clicked, spoke or typed the decision.
    decided_by: CardDecidedBy | None = None
    # Set aside by the rep's Not now until this moment, when it is back on Approvals and Home and
    # told again; null while it isn't. It still waits for the rep's yes.
    set_aside_until: float | None = None
    # Its yes failed with nothing gone and the rep hasn't dismissed it: it stays in front of them as
    # a stuck card, with Try again and Dismiss.
    stuck: bool = False
    # Atlas is checking whether it went, in Sent or on the calendar, by its card stamp: one whose
    # outcome is unknown (its `problem` is null meanwhile), or one tried again (`sending`) that
    # waits until its last try could no longer land. Nobody is asked about it while this holds.
    checking: bool = False
    # The fields this version changed from the one before it, its "Changed in this
    # revision": after a change in words, or Atlas's newer draft in place of one still waiting.
    # Its kind's field names ("subject", "body", "start"); empty for a first version.
    changed_in_revision: list[str] = Field(default_factory=list[str])
    # Its send is waiting out the provider's rate limit before Atlas tries again; null otherwise.
    rate_limited: CardRateLimited | None = None
    # Only a click approves it, never a spoken word: it spends money or credits (a Sales quote's
    # Pay and start among them), changes a money app, buys, or changes an Auto Review rule. The
    # engine decides; the app only reads it.
    click_only: bool
    # Set while a spoken yes on this card asks first: it is not click-only and its kind has fewer
    # than three confirmed spoken yeses. The engine still decides on the yes itself.
    spoken_confirm: SpokenConfirm | None = None
    # What it pays (shop, exact amount, payment method) when it spends money or credits: its
    # Approve then also needs the user's passkey (`passkey.begin`). Null for every other card.
    charge: CardCharge | None = None
    # What its yes does, on its key, in Compose, in the spoken hint and in the countdown: Send,
    # Book, Update, Cancel meeting, Accept, Add to note, Spend credits, Launch, Buy, Run, or the
    # word a tool's write declares (Comment, Create issue). The engine names it.
    yes_word: str
    # The words on its yes key where they say more than the yes word: a message names who it
    # reaches ("Send to Sam", "Send to Sam and 2 others"). Null: the key says the yes word. Never
    # spoken: saying the yes word still approves it.
    yes_key: str | None = None
    # The words on its no: Dismiss, or Deny on a card that only allows or refuses one call (a
    # routine change from a run someone else's message started: Allow once or Deny).
    # Whether Always allow can be pressed on a card holding one action (an Auto Review card with
    # a rule to save, or an action off the floor its level held); never on the floor or money.
    always_allow: bool = False
    # Whether Never can be pressed: a command for the user's computer, whose Never sets that
    # computer's Execution setting to Never allow and runs nothing.
    never_allow: bool = False
    # A held action the user decided with Always allow (its card reads "Always allowed"), not once.
    always_allowed: bool = False
    # On a chat's Auto Review card that expired with a rule to save: "offered" while its Always
    # allow next time can save that rule (`always_allow_next_time`), "saved" once the rule is in
    # Allow automatically. Null on every other card.
    allow_next_time: AllowNextTimeState | None = None
    # What to know before allowing a held action (its risk line, the caption under the
    # card), by what keeps it on the floor: "This can't be undone." for a delete, "This changes
    # who can see your files" for an access change; null when nothing stands out.
    risk: str | None = None
    no_word: str = "Dismiss"
    # The recorded result of an immutable tool-action card; never another instruction.
    action_result: str | None = None
    # What that write said it did, in the rep's words, as the card shows it.
    action_said: str | None = None
    # The write, on a tool.action card (a raw Google or Microsoft request's shows `request`).
    tool_action: ToolAction | None = None
    result_id: str | None = None
    # This provider accepted a messaging request; delivery has not been verified.
    provider_accepted: str | None = None
    # An email card the rep edited before it went: the email as Atlas wrote it, to see what changed.
    email_before: EmailDraft | None = None
    # What became of it, decided by the engine: its state, its pill's and settled line's words
    # and the reason behind them. On every card this engine sends; null from an older engine.
    outcome: CardOutcome | None = None
    # Its card group: the cards sharing this value (the same kind of
    # action, in the same account, from the same chat or piece of work) show as one card whose
    # Allow all or Send all decides them together (`approval.decide_all`). Null on a card that
    # keeps a card of its own: one the floor keeps, money and credits, a click-only card.
    group: str | None = None


class ApprovalRequestPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    card: ApprovalCard


class ApprovalUpdatePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    card: ApprovalCard


class ApprovalListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Only the cards the rep set aside with Not now, for Approvals' Set aside list.
    set_aside: bool = False
    # Also retain in-progress actions and recent receipts on Approvals.
    include_recent: bool = False


class ApprovalListResult(BaseModel):
    """Every card waiting for the rep's decision, from any session, newest first."""

    model_config = ConfigDict(extra="forbid")

    cards: list[ApprovalCard]


class ApprovalDecideParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approval_id: str
    # Older clients may approve only the original unchanged proposal.
    expected_revision: int = Field(default=1, ge=1)
    decision: ApprovalDecision
    decision_id: str | None = Field(default=None, min_length=1, max_length=128)
    # Only with approve: the fields of the card's kind the rep changed.
    edits: ApprovalEdits | None = None
    # Only with a pressed approve on an email or Slack draft card that offers `draft_rule`: the
    # user chose Allow these recipients, saved to Allow automatically once this send went and
    # dropped if it didn't (`draft_rule_outcome`). Refused, changing nothing, on any other card,
    # by voice, or when Allow automatically is full.
    allow_recipients: bool = False
    # A spoken approve on a click-only card is refused (needs a click) and changes nothing.
    by: DecisionBy = "pressed"
    # A spoken yes or dismiss: why the desktop says this card is lit (on arrival, opened by the
    # user, or just drafted by this Compose press). Read only when `by` is spoken.
    lit: LitBy | None = None
    # A spoken yes: the confirm id of the question the engine asked (NEEDS_A_CONFIRM's data).
    confirm_id: str | None = Field(default=None, min_length=1, max_length=128)
    # Only with approve or try_again on a card with a `charge`, which without it is refused
    # (NEEDS_A_PASSKEY) and changes nothing.
    passkey: PasskeyAssertion | None = None


class ApprovalDecideResult(BaseModel):
    """The card as the decision left it: dismissed, or sending (its outcome follows as an
    approval.update)."""

    model_config = ConfigDict(extra="forbid")

    card: ApprovalCard


class ApprovalValueParams(Keyed):
    """The rep's own figure for a card ("it's worth 30k"), in place of Atlas's."""

    model_config = ConfigDict(extra="forbid")

    approval_id: str
    # Whole cents (or the currency's minor unit); null forgets the rep's figure, so Atlas's is the
    # card's again.
    amount_cents: int | None = Field(gt=0)
    # ISO 4217, such as USD; null for the card's figure's currency (its deal's), else refused
    # asking which: never assumed.
    currency: str | None = Field(default=None, pattern=r"^[A-Za-z]{3}$")
    # Null for Atlas's figure's book, else grow.
    book: Book | None = None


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

    # A JPEG, base64.
    jpeg: str
