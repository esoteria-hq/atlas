"""A CRM's records as every CRM's client answers them, whatever the CRM: the objects it reads, and
people, companies, deals and activity (meetings, calls, notes, logged emails) in the same shapes,
so reading them into the Rolodex never asks which CRM it is; and a person or deal as a change the
rep asked for reads it (`CrmEditable`: the few fields Atlas may change on it, as they stand). Also
the one judgement call every CRM shares: where a CRM's deal stage sits on Atlas's ladder."""

import re
from dataclasses import dataclass, field
from typing import Any, Literal

from atlas.integrations.mail_types import MailAddress

# What a CRM object's records are in the Rolodex.
type CrmKind = Literal["person", "company", "deal", "activity"]
# Atlas's ladder, as the store's deals hold it.
type LadderStage = Literal["contacted", "replied", "meeting", "negotiating", "won", "lost"]
type ActivityKind = Literal["meeting", "call", "note", "email"]
# What the CRM says became of a meeting or call: completed (held), still scheduled, cancelled
# (or nobody came), or a call nobody answered.
type Outcome = Literal["completed", "scheduled", "cancelled", "missed"]
# What being on a CRM's deal proves its people are to the rep.
type DealProof = Literal["client", "prospect"]
# The fields Atlas may change on a CRM's record, when the rep asks: a deal's stage, amount, close
# date and next step; a person's title, phone and company. Nothing else.
type CrmField = Literal["stage", "amount", "close_date", "next_step", "title", "phone", "company"]


@dataclass(frozen=True)
class CrmObject:
    """One kind of record a CRM keeps, as Atlas reads it: its name there ("contacts"), which is
    its read position's (`crm:contacts`); what its records are in the Rolodex; and the word for
    one record ("contact"), which names it in its CRM link and where a fact was seen ("HubSpot
    contact 5512")."""

    name: str
    kind: CrmKind
    word: str


@dataclass(frozen=True)
class CrmPerson:
    id: str
    emails: tuple[str, ...]
    # First and last name as one ("" when none).
    name: str
    title: str
    phones: tuple[str, ...]
    linkedin: str
    # Their company as written on their record, and the CRM ids of the companies they're at.
    company: str
    companies: tuple[str, ...]
    # The CRM says they are a customer (HubSpot: lifecycle stage customer; Salesforce: at an
    # Account typed Customer): proof of a client.
    customer: bool
    rep_owns: bool
    # When the record last changed in the CRM (Unix seconds).
    changed_at: float


@dataclass(frozen=True)
class CrmCompany:
    id: str
    name: str
    # Its web domains (acme.com), lowercase.
    domains: tuple[str, ...]
    website: str
    industry: str
    # Its number of employees, as digits; "" when unknown.
    headcount: str
    linkedin: str
    rep_owns: bool
    changed_at: float


@dataclass(frozen=True)
class CrmDeal:
    id: str
    name: str
    # Where the CRM's stage sits on Atlas's ladder (`ladder_stage`), and the CRM's own label.
    stage: LadderStage
    stage_label: str
    # Its amount as decimal text ("20000.50"; "" when none) and ISO currency ("" when none).
    amount: str
    currency: str
    # YYYY-MM-DD; "" when none.
    close_date: str
    # The CRM ids of the people and companies on it.
    people: tuple[str, ...]
    companies: tuple[str, ...]
    rep_owns: bool
    changed_at: float
    # What the deal proves its people are (every CRM's: won, clients; open, prospects); None for a
    # lost one.
    proves: DealProof | None = None
    # The CRM's structured next step; empty when it has none or no such field.
    next_step: str = ""


@dataclass(frozen=True)
class CrmActivity:
    """A meeting, call, note or logged email in the CRM."""

    id: str
    kind: ActivityKind
    # When it happened (a meeting's start; Unix seconds).
    at: float
    subject: str
    # Its free text (a note's words, a call's or meeting's notes, a logged email's body).
    text: str
    # out: the rep reached them; in: they reached the rep; none for meetings and notes.
    direction: Literal["out", "in", "none"]
    outcome: Outcome
    # The CRM ids of the people, deals and companies it is on.
    people: tuple[str, ...]
    deals: tuple[str, ...]
    companies: tuple[str, ...]
    # A logged email's sender and recipients, as its headers say; empty for the rest.
    sender: MailAddress | None
    to: tuple[MailAddress, ...]
    cc: tuple[MailAddress, ...]
    # The rep owns it in the CRM (it was theirs: their meeting, their call, their email).
    rep_owns: bool
    changed_at: float
    # A logged email's RFC Message-ID, when the CRM keeps it ("" when it doesn't): the same email
    # in the rep's mailbox is then one touch with it, whichever is read first.
    message_id: str = ""


type CrmRecord = CrmPerson | CrmCompany | CrmDeal | CrmActivity


@dataclass(frozen=True)
class CrmEditable:
    """A person or deal in the rep's CRM as a change reads it now: the record as reading reads it
    (whose it is, when it last changed), the CRM's word for it ("deal"), its name, its owner's
    name, and each field Atlas may change on it in this CRM with what it holds ("" when empty): a
    stage by its label, an amount as decimal text ("20000"), a close date as YYYY-MM-DD, a phone,
    title, company or next step as written. A deal's `stages` are its pipeline's, in order, each
    label with the value the CRM is sent for it (HubSpot's stage id, Pipedrive's, Salesforce's
    API name)."""

    word: str
    record: CrmPerson | CrmDeal
    name: str
    # Who owns the record there, as the CRM names them; "" when it doesn't say.
    owner_name: str
    values: dict[CrmField, str]
    stages: dict[str, str]
    # A field Atlas changes in other accounts of this CRM that this account won't take, with why
    # (a Pipedrive without contact sync has no person's title).
    why_not: dict[CrmField, str] = field(default_factory=dict[CrmField, str])
    # A person's phones as the CRM answered them, labels and all, where a phone change sends the
    # whole list back (Pipedrive): every one but the primary is sent as it was.
    phones_as_read: tuple[dict[str, Any], ...] = ()


@dataclass(frozen=True)
class CrmPage:
    """One page of an object's records, in the order asked, and where the next page starts
    (None after the last). A first read, newest first, has read everything back to `reached`
    once the page is written: its oldest record's time unless the CRM says otherwise (a read of
    several lists in turn, `crm_lists`, says how far back every list has got)."""

    records: list[CrmRecord]
    cursor: str | None
    reached: float | None = None


@dataclass(frozen=True)
class ReadIn:
    """The CRM ids of the people and deals Atlas has read in from one connection (the rep's own,
    and those on the rep's deals or found live), which a CRM narrows a query for activity to
    where it can, so a teammate's activity elsewhere is never read in bulk."""

    people: tuple[str, ...] = ()
    deals: tuple[str, ...] = ()


_NEGOTIATING = re.compile(r"contract|proposal|negotiat|quote|commit", re.IGNORECASE)
_MEETING = re.compile(r"meeting|demo|presentation", re.IGNORECASE)
_QUALIFIED = re.compile(r"qualif", re.IGNORECASE)


def ladder_stage(
    label: str, *, closed: bool, won: bool | None = None, probability: float | None = None
) -> LadderStage:
    """Where a CRM's stage sits on Atlas's ladder (old Atlas's mapVendorStage): closed is won or
    lost (won when the CRM says so, or its chance is certain); open, the label decides first
    (contract, proposal, negotiation: negotiating; meeting, demo, presentation: meeting;
    qualified: replied), then a chance of 80% or more is negotiating; anything else contacted.
    The CRM's own label is always kept beside it, so a wrong rung shows."""
    if closed:
        return "won" if won is True or (won is None and probability == 1.0) else "lost"
    if _NEGOTIATING.search(label):
        return "negotiating"
    if _MEETING.search(label):
        return "meeting"
    if _QUALIFIED.search(label):
        return "replied"
    if probability is not None and probability >= 0.8:
        return "negotiating"
    return "contacted"
