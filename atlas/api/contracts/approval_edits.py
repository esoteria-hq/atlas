"""What the user may change on an approval card before approving it, by the card's kind
(`ApprovalEdits`, which approval.decide carries): a calendar card's fields, a Slack message's or a
text's words and files, a note's words, a CRM card's new values, a website card's text fields and
a cost card's count; an email's are `approval_email.EmailEdits`."""

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.approval_email import EmailEdits


class CalendarEdits(BaseModel):
    """The user's changes to a calendar card; a field left out stays as Atlas proposed it."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = None
    start: str | None = None
    end: str | None = None
    attendees: list[str] | None = None
    location: str | None = None
    description: str | None = None


class SlackEdits(BaseModel):
    """The user's change to a Slack card: its words, and which of its files stay.

    Where it goes, and a file to add, are changed by asking Atlas again."""

    model_config = ConfigDict(extra="forbid")

    text: str | None = Field(
        default=None,
        description=(
            "The words as the user reads them (the card's `text`, @Name for a mention): "
            "each piece of Slack's markup whose words the user left as they were (@Priya "
            "Rao, #acme-deal, @channel, a link) stays that markup; everything else goes "
            "as the user typed it."
        ),
    )
    files: list[int] | None = Field(
        default=None,
        description=(
            "The positions (from 0) of the card's files that stay, in the card's order, "
            "as an email card's `files`; with none left the words post alone."
        ),
    )


class CrmEdits(BaseModel):
    """The user's changes to a CRM card's new values and note; the rest stay as proposed.

    Only the fields the card changes may be edited, and only a note it adds."""

    model_config = ConfigDict(extra="forbid")

    stage: str | None = None
    amount: str | None = None
    close_date: str | None = None
    next_step: str | None = None
    title: str | None = None
    phone: str | None = None
    company: str | None = None
    note: str | None = None


class WordsEdits(BaseModel):
    """The user's change to words added to a note on their Mac: its words only."""

    model_config = ConfigDict(extra="forbid")

    text: str | None = None


class TextEdits(BaseModel):
    """The user's change to a text card: its words, and which of its files stay.

    Who it goes to, and a file to add, are changed by asking Atlas again; words or a file must
    be left to send."""

    model_config = ConfigDict(extra="forbid")

    text: str | None = None
    files: list[int] | None = Field(
        default=None,
        description=(
            "The positions (from 0) of the card's files that stay, in the card's order, "
            "as an email card's `files`; with none left the words go alone."
        ),
    )


class CountEdits(BaseModel):
    """The user's change to a cost card: how many it covers, the first that many on the list."""

    model_config = ConfigDict(extra="forbid")

    count: int | None = None


class BrowserEdits(BaseModel):
    """The user's words for a browser card's text fields; a field left out keeps Atlas's words."""

    model_config = ConfigDict(extra="forbid")

    fields: dict[str, str] = Field(description="Field label -> the words it should hold.")


# The user's changes to a card before approving it, by the card's kind.
type ApprovalEdits = (
    EmailEdits
    | CalendarEdits
    | SlackEdits
    | WordsEdits
    | TextEdits
    | CrmEdits
    | BrowserEdits
    | CountEdits
)
