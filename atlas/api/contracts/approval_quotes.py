"""A Sales quote on the wire: the Quote card's body, in exact millionths of a dollar.

`ApprovalCard.quote`, on a `sales.quote` card: each line of Atlas-supplied work with how many at
most, the price each and the most it can cost; for a campaign Atlas runs, what it sends (the rep's
mailbox, or how many of its Atlas mailboxes, and how many emails each person gets over how long) and
the footer every email ends with; for Atlas mailboxes, how many and for how many months (the months
buttons change it: `approval.quote_months`) and, once bought, how many are ready to send; for a
renewal quote, when the mailboxes it renews end and until when it keeps them; the
"up to" total; the rep's Atlas balance, what Pay and start sets aside and what it leaves; why Pay is
held back, if it is (gone stale, more than the balance or no longer covered by it, Atlas's lookups
paused, or past the rep's share of them this month); and once the quote has settled, its receipt.
Atlas's suppliers are never named."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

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
    # In the rep's words, such as "Find work emails".
    what: str
    # How many at most, the price of each one found, and the most the line can cost (both 0 for
    # a free step).
    most: int
    # An Atlas mailbox's price each is a month's, a mailbox domain's a year's, the most it can cost
    # being for every month (or year) the quote pays for; null for every other step.
    per: QuotePer | None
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
    # The rep pressed Stop, or the task failed: what was found and charged is kept, the rest
    # went back.
    stopped: bool
    # Why Atlas's lookups paused before the work finished, in plain words (its data allowance was
    # used up); null when they didn't.
    paused: str | None
    # When the Atlas mailboxes it bought end, in seconds since the epoch; null when it bought none.
    mailboxes_end_at: float | None


class QuoteSending(BaseModel):
    """What a campaign Atlas runs sends: from the rep's own connected mailbox, or from Atlas
    mailboxes (the ones the quote buys, or those the rep already has), how many emails each person
    gets, over how many days (0: all on one day)."""

    model_config = ConfigDict(extra="forbid")
    # The rep's own address it sends from; null when Atlas mailboxes send it.
    mailbox: str | None
    # How many Atlas mailboxes send it; null when the rep's own does.
    atlas_mailboxes: int | None
    # They are the Atlas mailboxes the rep already has, bought on an earlier quote, not ones this
    # quote buys: "From your 4 Atlas mailboxes".
    owned: bool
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
    """What a renewal quote renews: Atlas mailboxes the rep has, ending `ends_at`, kept until
    `until` for the months chosen (both in seconds since the epoch).

    Atlas posts it a week before they end, in the chat that bought them; Pay and renew moves
    their end on."""

    model_config = ConfigDict(extra="forbid")
    ends_at: float
    until: float


class SalesQuote(BaseModel):
    """Atlas's offer to supply this work for at most `maximum_micro_usd`, paid by Pay and start.

    Nothing is set aside or done before the rep presses it, which a spoken approve never does."""

    model_config = ConfigDict(extra="forbid")
    # Who it is for, in one line, such as "The 25 people you listed".
    who: str
    lines: list[QuoteLine]
    # For a campaign Atlas runs: what it sends, and the lines every email ends with (the rep's
    # company and business postal address, then the reply-stop line); both null otherwise.
    sending: QuoteSending | None
    footer: str | None
    # The Atlas mailboxes it buys (a renewal: those it renews); null when it buys none.
    mailboxes: QuoteMailboxes | None
    # For a renewal quote, the Atlas mailboxes it keeps longer; null for any other quote.
    renewing: QuoteRenewing | None
    # Once they are bought, how many of them are ready to send, of how many (nothing sends from
    # them while any is getting ready); null before then, or when it buys none.
    mailboxes_ready: QuoteMailboxesReady | None
    # The most it can cost: every line's most, exactly ("up to").
    maximum_micro_usd: int
    # What Pay and start sets aside from the Atlas balance: the maximum rounded up to the cent.
    set_aside_micro_usd: int
    # The rep's available Atlas balance (while it waits: now), and what it leaves at least.
    balance_micro_usd: int
    left_after_micro_usd: int
    # Why Pay is held back, in plain words: the quote has gone stale (a day old, or priced before
    # the price list changed), Atlas's lookups are paused (its data allowance used up), it's more
    # than the balance, the balance has gone down since and no longer covers it, or it could use
    # more of Atlas's lookups than the rep's share has left this month; null when it can be paid.
    held_back: str | None
    # When it goes stale, a day after Atlas priced it (a change in words prices it again), in
    # seconds since the epoch.
    expires_at: float
    # Once the quote has settled (its task ended): what it found and charged; null before.
    receipt: QuoteReceipt | None
