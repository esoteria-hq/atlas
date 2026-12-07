"""What each kind of approval card proposes to do: a calendar change, a raw Google or Microsoft
request, a Slack message, a CRM change, a note added, a text, a tool's action, a website's button,
and the thing in one of the user's apps a card is about."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.approval_email import CardFile

type CalendarAction = Literal["create", "update", "cancel", "respond"]
type SlackDestinationKind = Literal["channel", "private_channel", "dm", "group_dm"]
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
    kind: SlackDestinationKind = Field(
        description="A public or private channel, a DM with one person, or a group DM."
    )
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
    """A Slack message exactly as it will be posted, as the user, in `workspace`."""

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
    """A change to a deal or person in the user's CRM, exactly as its yes makes it."""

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
    """A text exactly as it will be sent from Messages on the user's Mac `mac`.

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
    """A text field on a web page: the label the user sees beside it, and its words."""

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
