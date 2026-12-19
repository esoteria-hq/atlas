"""The Rolodex's pages on the WebSocket: the list (rolodex.pages), one page whole
(rolodex.page), a source note (rolodex.source), History (rolodex.history) and its undo
(rolodex.undo), and the rolodex.changed event that follows every change."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed

# A deal with a story and a topic several people share have pages of their own
# (docs/adr/2026-11-26-deals-and-topics-get-rolodex-pages.md); a group has none the app shows.
type PageKind = Literal["person", "company", "deal", "topic"]
type CreatableKind = Literal["person", "company"]
# Who left someone out: the user, or they asked.
type LeftOutBy = Literal["user", "them"]
# What someone is to the user, as a page's top block may say (atlas.store.rolodex_top_block).
type Relationship = Literal[
    "client",
    "prospect",
    "partner",
    "investor",
    "advisor",
    "vendor",
    "personal",
    "not_needed",
    "unsure",
]
# Whose a promise is: the user's, or theirs.
type OwedBy = Literal["user", "them"]
# Who made a change in History: Atlas, or the user.
type ChangeBy = Literal["atlas", "user"]
# The tab a person shows on, worked out from their page's top block each time it is asked.
type RolodexTab = Literal[
    "clients",
    "prospects",
    "partners",
    "investors",
    "advisors",
    "vendors",
    "not_sure_yet",
    "no_reply_yet",
    "pitches",
    "colleagues",
    "personal",
]
# A list `rolodex.pages` answers a page of rows from: each of the Rolodex's tabs (a person's own
# tab, those the user owes, those going cold, the companies, the deal pages, the topic pages, and
# everyone but pitches), and the area boards' two (prospects and clients with something open, and
# everyone waiting on the user).
type ListTab = Literal[
    "all",
    "owed",
    "clients",
    "prospects",
    "partners",
    "investors",
    "advisors",
    "vendors",
    "colleagues",
    "cold",
    "not_sure_yet",
    "no_reply_yet",
    "pitches",
    "personal",
    "companies",
    "deals",
    "topics",
    "pipeline",
    "waiting",
]


class RolodexChangedPayload(BaseModel):
    """The Rolodex changed (a reading, a change Atlas made, or the user's): read it again."""

    model_config = ConfigDict(extra="forbid")


class OpenDeal(BaseModel):
    """An open deal: amount in its own currency, stage, close and when anyone on it was in touch."""

    model_config = ConfigDict(extra="forbid")
    name: str = Field(
        description=(
            "Its name in its company's deals: the company and this name are the deal, however "
            "many people's rows carry it."
        )
    )
    amount: float
    currency: str
    stage: str
    close: str | None = Field(
        description=(
            "The day it is expected to close (YYYY-MM-DD); None when the CRM or page names none."
        ),
    )
    last_touch: str | None = Field(
        description=(
            "The latest last touch among its people, or everyone at its company when it names no "
            "one (YYYY-MM-DD); None when none of them was ever in touch."
        )
    )


class PageLink(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str
    name: str | None = Field(
        description="The linked page's name; None when the link names a page not written yet."
    )


class PageDeal(BaseModel):
    """A deal as its company page's `deals` entry holds it, the one home of its stage, amount and
    close date."""

    model_config = ConfigDict(extra="forbid")
    name: str
    stage: str
    crm_stage: str | None
    amount: float | None
    currency: str | None
    close: str | None
    people: list[PageLink]
    page: str | None = Field(
        description=(
            "Its deal page's path (deals/northwind-pilot.md), once its story has one: "
            "opened with rolodex.page like any page."
        )
    )


class RolodexPageEntry(BaseModel):
    """One page as the Rolodex's list shows it, from its top block."""

    model_config = ConfigDict(extra="forbid")
    path: str = Field(
        description=(
            "Its path in the folder (people/priya-shah.md, companies/northwind.md, "
            "deals/…, topics/…)."
        )
    )
    kind: PageKind
    name: str
    title: str | None
    company: str | None = Field(
        description=(
            "A person's company, or the company whose deal a deal page is: its page's "
            "path and name (the name is the path's while it has none)."
        )
    )
    company_name: str | None
    relationship: Relationship | None
    colleague: bool
    pitch: bool
    left_out: LeftOutBy | None
    last_touch: str | None = Field(
        description="The day they were last in touch (YYYY-MM-DD); None when never."
    )
    waiting_on_user: bool
    user_owes: int = Field(description="How many open things the user owes them.")
    labels: list[str]
    updated: str = Field(description="The day the page was last written (YYYY-MM-DD).")
    tab: RolodexTab | None = Field(
        description="The tab a person shows on; None for a company or someone shown on no tab."
    )
    emails: list[str] = Field(description="Their email addresses, as their page holds them.")
    open_deal: OpenDeal | None = Field(
        description=(
            "A person's largest open deal with an amount (theirs by name, else their "
            "company's); a deal page's own, while it is open and has one."
        )
    )
    deal: PageDeal | None = Field(
        description=(
            "A deal page's entry in its company page's deals, read from there; None for "
            "any other page, and for a deal page whose entry is gone."
        )
    )
    people: list[PageLink] = Field(
        description=(
            "A deal's or a topic's people, as its top block lists them, so its row can "
            "name who is in it; empty for a person or a company."
        )
    )
    shown_on: list[ListTab] = Field(
        description=(
            "Every list the page shows on, on the user's day: the app filters a Find's "
            "answer by it."
        )
    )


class RolodexFillStopped(BaseModel):
    """A source whose lost sign-in stopped the first fill partway: its connection, which Reconnect
    opens, and its app as the user knows it ("Google")."""

    model_config = ConfigDict(extra="forbid")
    connection_id: str
    app: str
    account: str | None = Field(
        description=(
            "The connection's address when the user has more than one of its app, so the "
            "line says which; None otherwise."
        )
    )


class RolodexFirstFill(BaseModel):
    model_config = ConfigDict(extra="forbid")
    begun: bool
    done: bool
    going_on: bool = Field(
        description=(
            "A source not stopped is still owed its fill, so its progress shows beside a "
            "stopped one."
        )
    )
    reached_back_to: str | None = Field(
        description=(
            "The oldest day it has read back to (YYYY-MM-DD); None before it says, and "
            "once every source still filling has read back as far as it goes."
        )
    )
    people_left: int | None = Field(
        description=(
            "How many people are left to read once a source's mail and meetings are read "
            "back; None while none is."
        )
    )
    stopped_by: RolodexFillStopped | None = Field(
        description=(
            "Not done because a source's sign-in was lost before its fill was; None while none was."
        )
    )


class RolodexPagesParams(BaseModel):
    """Which rows to answer: the person pages `named` guests are, else the pages holding `words`,
    else one list's rows in its order."""

    model_config = ConfigDict(extra="forbid")
    tab: ListTab = Field(
        default="all",
        description=(
            "The list whose rows are answered; a Find's or `named`'s rows are on every list."
        ),
    )
    limit: int = Field(
        default=50,
        description=(
            "How many rows to answer (1 to 200) past the first `skip` of the list, or of "
            "a Find's best."
        ),
    )
    skip: int = 0
    words: str | None = Field(
        default=None, description="Only pages holding every word (each as a prefix), best first."
    )
    named: list[str] | None = Field(
        default=None,
        description=(
            "The person pages these guests are, as a calendar lists them: an address one "
            "of its handles, or a name (its own, or the one an address of theirs reads "
            "as: dana.kim@… is Dana Kim)."
        ),
    )
    reach: int = Field(
        default=0,
        description="How many of Within reach to answer, most ties first; none unless asked.",
    )


class ReachEntry(BaseModel):
    """Someone with a page the user has never been in touch with, tied directly to someone they
    have: who could introduce them."""

    model_config = ConfigDict(extra="forbid")
    page: PageLink
    via: list[PageLink]


class TabCount(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tab: ListTab
    count: int


class RolodexPagesResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pages: list[RolodexPageEntry]
    more: bool = Field(description="Whether the list holds rows past these.")
    counts: list[TabCount] = Field(
        description=(
            "How many rows each list holds: of every page, or of a Find's or `named`'s pages."
        )
    )
    first_fill: RolodexFirstFill
    within_reach: list[ReachEntry] = Field(
        description=(
            "The first `reach` of Within reach, most ties first, and how many it holds in all."
        )
    )
    within_reach_count: int


class PageOwed(BaseModel):
    model_config = ConfigDict(extra="forbid")
    who: OwedBy
    what: str
    due: str | None
    lapsed: bool = Field(
        description=(
            "Nothing between them for three weeks or more, and no due date still ahead: "
            "no longer pushed as the next step."
        )
    )


type WhoseMove = Literal["user", "them", "none"]


class PageStanding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    move: WhoseMove = Field(
        description="Whose move it is: the user's, theirs, or nobody's (where things simply stand)."
    )
    text: str


class PageOverview(BaseModel):
    """What a page says first: who they are, where things stand, and the next step
    (`atlas.store.rolodex_overview`)."""

    model_config = ConfigDict(extra="forbid")
    who: str
    standing: list[PageStanding]
    next: str | None
    written: str = Field(description="When it was written (YYYY-MM-DD).")


class PageSection(BaseModel):
    """One section of a page's body (`atlas.store.rolodex_sections`)."""

    model_config = ConfigDict(extra="forbid")
    heading: str
    preview: str | None = Field(
        description=(
            "Its line under the heading while folded; None when the overview has none for it."
        )
    )
    markdown: str


class PagePerson(BaseModel):
    """Someone at a company, as the company's page shows them."""

    model_config = ConfigDict(extra="forbid")
    path: str
    name: str
    title: str | None
    handle: str | None = Field(
        description=(
            "Their first handle as their own page shows it, an email address before any "
            "other; None when their page holds none."
        )
    )


type ConnectionKind = Literal["mutual", "path", "intro"]


class PageConnection(BaseModel):
    """A relationship path Atlas found across pages: a mutual contact (`mutual`), a multi-hop
    warm path (`path`), or someone this person can introduce the user to (`intro`)."""

    model_config = ConfigDict(extra="forbid")
    kind: ConnectionKind
    via: list[PageLink] = Field(
        description=(
            "The people along the path (`mutual` holds one shared contact; `path` holds the "
            "intermediate contacts in order; `intro` holds the person reachable through this page)."
        )
    )
    reason: str | None = Field(
        description=(
            "A plain sentence from the pages explaining how they know each other, said to the "
            "user; None when no readable tie line sits on either page."
        )
    )


class RolodexPage(BaseModel):
    """One page whole: its entry, what its top block holds, and the markdown below it."""

    model_config = ConfigDict(extra="forbid")
    entry: RolodexPageEntry
    version: str = Field(description="The version it was read at.")
    handles: list[str]
    website: str | None = Field(
        description=(
            "A company's website and email domains, as its page holds them; None and "
            "empty for a person."
        )
    )
    domains: list[str]
    people: list[PagePerson] = Field(
        description=(
            "A company's people, by name: the person pages naming it as their company, "
            "and those on its deals naming no company; a deal's or a topic's people, as "
            "its top block lists them; empty for a person."
        )
    )
    companies: list[PageLink] = Field(
        description=(
            "A topic's companies, and a deal page's company, as its top block names them; "
            "empty for a person or a company."
        )
    )
    owes: list[PageOwed]
    deals: list[PageDeal] = Field(
        description=(
            "A company's deals; empty for every other page (a deal page's own is its "
            "entry's `deal`)."
        )
    )
    body: str = Field(
        description=(
            'The markdown below the top block, as Atlas wrote it (about "the user", as '
            "the model reads it), and as the app shows it, said to the user "
            "(`atlas.memory.addressing.as_you`)."
        )
    )
    shown_body: str
    links_to: list[PageLink]
    linked_from: list[PageLink]
    connections: list[PageConnection] = Field(
        description=(
            "Warm paths and mutual or introducible contacts computed across pages, in plain "
            "relationship terms."
        ),
    )
    overview: PageOverview | None = Field(
        description=(
            'The page\'s overview, said to the user, shown first under "At a glance"; None '
            "while it has none, or its words changed since it was written (Atlas then "
            "writes a fresh one, and the app hears rolodex.changed)."
        )
    )
    sections: list[PageSection] = Field(
        description=(
            "The page's body as the app folds it: each section's markdown as written, "
            "said to the user, with its preview from the overview."
        )
    )


class RolodexPageParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str | None = Field(
        default=None,
        description=(
            "The page's path; or, when None, the page holding `handle` (an email address or phone)."
        ),
    )
    handle: str | None = None


class RolodexPageResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    page: RolodexPage | None = Field(description="None when no page is at the path.")


class RolodexSourceParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(description="A source note's path (raw/2026/10/gm-18c2.md).")


class RolodexSourceResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str | None = Field(
        description=(
            "The note's markdown below its top block (where the item lives, Atlas's own), "
            'said to the user ("you" for "the user"); None when there is none at the '
            "path."
        )
    )


class RolodexChange(BaseModel):
    """One change in History."""

    model_config = ConfigDict(extra="forbid")
    id: str
    at: str = Field(description="When, as ISO 8601.")
    by: ChangeBy
    why: str
    paths: list[str]


class RolodexHistoryParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str | None = Field(
        default=None, description="One file's changes; None for the whole Rolodex's."
    )
    limit: int = 50
    skip: int = Field(
        default=0,
        description=(
            "How many of the newest changes to leave out: History's older changes are "
            "read past them."
        ),
    )


class RolodexHistoryResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    changes: list[RolodexChange] = Field(description="Newest first.")


class RolodexUndoParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    change: str = Field(description="A change's id from rolodex.history.")


class RolodexUndoResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    change: RolodexChange = Field(description="The change that undid it.")


class RolodexCreateParams(Keyed):
    """Create a new person or company page directly in the Rolodex."""

    model_config = ConfigDict(extra="forbid")
    kind: CreatableKind
    name: str
    handles: list[str] = Field(default_factory=list)
    title: str | None = None
    company: str | None = None
    relationship: Relationship | None = None
    domains: list[str] = Field(default_factory=list)
    website: str | None = None
    industry: str | None = None
    notes: str | None = None


class RolodexCreateResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str
    change: RolodexChange


class RolodexMergeParams(Keyed):
    """Merge `merge_path` into `keep_path` atomically, rewriting incoming links."""

    model_config = ConfigDict(extra="forbid")
    keep_path: str
    merge_path: str


class RolodexMergeResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str
    merged: str
    rewritten: list[str]
    change: RolodexChange
