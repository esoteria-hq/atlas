"""What work is worth on the wire, as the engine works it out from the Rolodex, never the model.

A card's value, a deal's book (`atlas.store.worth`), and what the month's work
that went out is worth: `worth.tally` and a routine's worth (`atlas.store.month_worth`)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# Grow: new business. Save: keeping a customer (a renewal, an expansion, a customer won before).
type Book = Literal["grow", "save"]
# Whose figure it is: Atlas's, worked out from a deal, or the rep's own word (approval.value).
type SaidBy = Literal["atlas", "rep"]
# A card's Grow, Save or Answer (GLOSSARY: Card category): the longer-term outcome its work
# supports. It never sets a worth or counts toward the Month line.
type ProductivityCategory = Literal["grow", "save", "answer"]


class Worth(BaseModel):
    """What some work is worth: the open deal it reaches, or the rep's own figure ("You said").

    A figure in its book and its own currency; a client never adds it to one in another."""

    model_config = ConfigDict(extra="forbid")

    # Null only for the rep's figure on work no deal is behind.
    deal_id: str | None
    # Whole cents (or the currency's minor unit) and its ISO 4217 code, such as USD.
    amount_cents: int
    currency: str
    book: Book
    # What it rests on, in a few words: the deal's name, such as "Acme pilot".
    basis: str
    # How it was worked out, in one sentence: "Acme's open deal, $40,000 at Proposal, read from
    # HubSpot deal 18273645 on 3 Oct".
    how: str
    # Where the amount was read, such as "HubSpot deal 18273645"; null when Atlas can't say;
    # "You said" for the rep's own figure.
    source: str | None
    # atlas: worked out from the deal. rep: the rep's own figure, which replaces Atlas's.
    by: SaidBy


class WorthEstimate(BaseModel):
    """Atlas's own estimate of what an Atlas card's work is worth, with no open deal behind it,
    read as a deal's figure is: "$40,000 Grow · Wingtip's 40-seat plan · Atlas's estimate", How?
    opening its arithmetic and sources. It never counts toward the Month line or What Atlas did's
    totals."""

    model_config = ConfigDict(extra="forbid")

    # Whole cents (or the currency's minor unit) and its ISO 4217 code, such as USD.
    amount_cents: int
    currency: str
    # What the figure is for, in a few words: "Wingtip's 40-seat plan".
    basis: str
    # How it was worked out, in plain arithmetic: "40 seats × $1,000 a year".
    how: str
    # Where the numbers came from: "Wingtip's careers page, 40 sales roles posted this week".
    source: str


class MonthFigure(BaseModel):
    """A month's worth in one book and one currency, each deal counted once.

    Each deal is at the amount kept with its newest card that went out. A client never adds the
    figure to one in another currency."""

    model_config = ConfigDict(extra="forbid")

    book: Book
    amount_cents: int
    currency: str
    # The deals it rests on, largest first: "Acme pilot and Globex renewal".
    basis: str
    # How it adds up, in one sentence: "Acme pilot $40,000 and Initech pilot $10,000, from 3
    # drafts that went out; each deal counted once, at its latest amount".
    how: str


class WorthTallyParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The rep's calendar month, such as "2026-10"; null for the one under way.
    month: str | None = Field(default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$")


class WorthTallyResult(BaseModel):
    """The month at a glance: Home's month line and What Atlas did's doors."""

    model_config = ConfigDict(extra="forbid")

    # The month counted, such as "2026-10", in the rep's time zone.
    month: str
    # What the cards that went out in it are worth: one figure per book and currency, dollars
    # first and Grow before Save; none when nothing that went out had a deal behind it.
    figures: list[MonthFigure]
    # How many cards went in it with no Grow or Save figure, their tag Answer; a chat reply is
    # none (`month_worth.ANSWERED`).
    answers: int
