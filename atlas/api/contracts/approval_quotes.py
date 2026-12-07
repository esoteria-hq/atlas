"""A Sales quote on the wire: the Quote card's body, in exact millionths of a dollar."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# Each step of Atlas-supplied work a quote can price: finding companies, the people at them, their
# work emails and US phones, job postings and enrichment; Atlas mailboxes and their domains;
# and Research and writing, which is free.
type QuoteStep = Literal[
    "companies",
    "people",
    "work_emails",
    "phones",
    "jobs",
    "enrichment",
    "mailboxes",
    "domains",
    "research_and_writing",
]
# What an Atlas mailbox's or a mailbox domain's price each is for: a month, or a year.
type QuotePer = Literal["month", "year"]


class QuoteLine(BaseModel):
    """One step of the work, priced by the engine, never by the model.

    From the server's price list; Atlas mailboxes and their domains from the supplier's price check
    of the exact order."""

    model_config = ConfigDict(extra="forbid")
    step: QuoteStep
    what: str = Field(description='In the user\'s words, such as "Find work emails".')
    most: int = Field(
        description=(
            "How many at most, the price of each one found, and the most the line can "
            "cost (both 0 for a free step)."
        )
    )
    per: QuotePer | None = Field(
        description=(
            "An Atlas mailbox's price each is a month's, a mailbox domain's a year's, the "
            "most it can cost being for every month (or year) the quote pays for; null "
            "for every other step."
        )
    )
    price_each_micro_usd: int
    most_cost_micro_usd: int


class QuoteLineReceipt(BaseModel):
    """What one step did: found of quoted, those not found (free) and what it charged, exactly."""

    model_config = ConfigDict(extra="forbid")
    step: QuoteStep
    what: str
    quoted: int
    found: int
    not_found: int
    charged_micro_usd: int


class QuoteReceipt(BaseModel):
    """A settled quote's receipt: each line, the total charged, what went back, the balance after,
    and whether the work stopped before it finished.

    The total charged is the lines' exact sum rounded once to the cent."""

    model_config = ConfigDict(extra="forbid")
    lines: list[QuoteLineReceipt]
    charged_micro_usd: int
    returned_micro_usd: int
    balance_micro_usd: int
    stopped: bool = Field(
        description=(
            "The user pressed Stop, or the task failed: what was found and charged is "
            "kept, the rest went back."
        )
    )
    paused: str | None = Field(
        description=(
            "Why Atlas's lookups paused before the work finished, in plain words (its "
            "data allowance was used up); null when they didn't."
        )
    )
    mailboxes_end_at: float | None = Field(
        description=(
            "When the Atlas mailboxes it bought end, in seconds since the epoch; null "
            "when it bought none."
        )
    )


class QuoteSending(BaseModel):
    """What a campaign Atlas runs sends: from the user's own connected mailbox, or from Atlas
    mailboxes (the ones the quote buys, or those the user already has), how many emails each person
    gets, over how many days (0: all on one day)."""

    model_config = ConfigDict(extra="forbid")
    mailbox: str | None = Field(
        description="The user's own address it sends from; null when Atlas mailboxes send it."
    )
    atlas_mailboxes: int | None = Field(
        description="How many Atlas mailboxes send it; null when the user's own does."
    )
    owned: bool = Field(
        description=(
            "They are the Atlas mailboxes the user already has, bought on an earlier "
            'quote, not ones this quote buys: "From your 4 Atlas mailboxes".'
        )
    )
    emails: int
    over_days: int


class QuoteMailboxes(BaseModel):
    """The Atlas mailboxes a quote buys: how many, and for how many months.

    The months are the card's 1, 3 and 12 buttons, or any number in words."""

    model_config = ConfigDict(extra="forbid")
    count: int
    months: int


class QuoteMailboxesReady(BaseModel):
    """How many of a paid quote's Atlas mailboxes are ready to send, of how many it bought."""

    model_config = ConfigDict(extra="forbid")
    ready: int
    of: int


class QuoteRenewing(BaseModel):
    """What a renewal quote renews: Atlas mailboxes the user has, ending `ends_at`, kept until
    `until` for the months chosen (both in seconds since the epoch).

    Atlas posts it a week before they end, in the chat that bought them; Pay and renew moves
    their end on."""

    model_config = ConfigDict(extra="forbid")
    ends_at: float
    until: float


class SalesQuote(BaseModel):
    """Atlas's offer to supply this work for at most `maximum_micro_usd`, paid by Pay and start.

    Nothing is set aside or done before the user presses it, which a spoken approve never does."""

    model_config = ConfigDict(extra="forbid")
    who: str = Field(description='Who it is for, in one line, such as "The 25 people you listed".')
    lines: list[QuoteLine]
    sending: QuoteSending | None = Field(
        description=(
            "For a campaign Atlas runs: what it sends, and the lines every email ends "
            "with (the user's company and business postal address, then the reply-stop "
            "line); both null otherwise."
        )
    )
    footer: str | None
    mailboxes: QuoteMailboxes | None = Field(
        description=(
            "The Atlas mailboxes it buys (a renewal: those it renews); null when it buys none."
        )
    )
    renewing: QuoteRenewing | None = Field(
        description=(
            "For a renewal quote, the Atlas mailboxes it keeps longer; null for any other quote."
        )
    )
    mailboxes_ready: QuoteMailboxesReady | None = Field(
        description=(
            "Once they are bought, how many of them are ready to send, of how many "
            "(nothing sends from them while any is getting ready); null before then, or "
            "when it buys none."
        )
    )
    maximum_micro_usd: int = Field(
        description='The most it can cost: every line\'s most, exactly ("up to").'
    )
    set_aside_micro_usd: int = Field(
        description=(
            "What Pay and start sets aside from the Atlas balance: the maximum rounded up "
            "to the cent."
        )
    )
    balance_micro_usd: int = Field(
        description=(
            "The user's available Atlas balance (while it waits: now), and what it leaves at least."
        )
    )
    left_after_micro_usd: int
    held_back: str | None = Field(
        description=(
            "Why Pay is held back, in plain words: the quote has gone stale (a day old, "
            "or priced before the price list changed), Atlas's lookups are paused (its "
            "data allowance used up), it's more than the balance, the balance has gone "
            "down since and no longer covers it, or it could use more of Atlas's lookups "
            "than the user's share has left this month; null when it can be paid."
        )
    )
    expires_at: float = Field(
        description=(
            "When it goes stale, a day after Atlas priced it (a change in words prices it "
            "again), in seconds since the epoch."
        )
    )
    receipt: QuoteReceipt | None = Field(
        description=(
            "Once the quote has settled (its task ended): what it found and charged; null before."
        )
    )
