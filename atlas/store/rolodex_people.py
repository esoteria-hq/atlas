"""The Rolodex's pages as the rest of the engine asks of them: whose page an address is, their
name, who is Left out (and leaving someone out at once, because a send must never wait for a
reading), the deals on the company pages, CRM links, the user's own addresses and who is outside
their company (.scratch/rolodex-wiki/spec.md, Features that read the Rolodex). Beside Left out,
code writes a page only to keep it in step with a CRM change the user asked for: the record's
link, and a changed deal's fields (`link_crm`, `crm_person`, `update_deal`, a new amount in the
words of its page, its people's pages and the index too), or a figure the user gave a card of a
deal, since a stale page would mislead Worth and drafts until the next reading."""

import copy
import datetime
import re
import sqlite3
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass
from typing import Any, Literal, cast

import yaml

from atlas.store import db, own_addresses, rolodex_forgotten
from atlas.store import rolodex_page_checks as page_checks
from atlas.store import rolodex_pages as pages
from atlas.store.connections import Connection
from atlas.store.rolodex_figures import respelled
from atlas.store.rolodex_index_lines import index_entry
from atlas.store.rolodex_page_index import IndexedPage
from atlas.store.rolodex_pages import INDEX, Change, Refused
from atlas.store.rolodex_rules import company_domain
from atlas.store.rolodex_top_block import (
    TopBlockProblem,
    normal_handle,
    parse_top_block,
    split_page,
    top_fields,
)

type LeftOutBy = Literal["them", "user"]


@dataclass(frozen=True)
class LeftOut:
    """Someone Atlas drafts nothing to: their page, name, who left them out and why."""

    path: str
    name: str
    by: LeftOutBy
    why: str | None
    source: str
    handles: tuple[str, ...]


@dataclass(frozen=True)
class Deal:
    """One deal on a company's page."""

    # `companies/<slug>.md#<deal name>`: how the rest of the engine names a deal.
    key: str
    company: str
    company_name: str
    name: str
    stage: str
    crm_stage: str | None
    amount: float | None
    currency: str | None
    close: str | None
    next_step: str | None
    people: tuple[str, ...]
    crm: Mapping[str, str] | None
    # Where the deal was read: a source note's path (raw/…), or the words the page gives.
    source: str | None = None
    # Its deal page's path (deals/<slug>.md), once its story has one.
    page: str | None = None

    @property
    def open(self) -> bool:
        return self.stage not in {"won", "lost"}


def people_on(deal: Deal, people: Sequence[IndexedPage]) -> list[IndexedPage]:
    """The deal's people among `people`, or everyone at its company when it names no one."""
    named = [p for p in people if p.path in deal.people]
    if named or deal.people:
        return named
    return [p for p in people if f"{p.top.get('company')}.md" == deal.company]


def last_in_touch(
    deal: Deal, people: Sequence[IndexedPage]
) -> tuple[IndexedPage, datetime.date] | None:
    """Whoever on the deal (`people_on`) the user was in touch with last, and that day by their
    page; None when no one on it names a day."""
    touched: list[tuple[datetime.date, IndexedPage]] = []
    for page in people_on(deal, people):
        said = page.top.get("last_touch")
        try:
            touched.append((datetime.date.fromisoformat(str(said)[:10]), page))
        except ValueError:
            continue
    if not touched:
        return None
    day, page = max(touched, key=lambda pair: pair[0])
    return page, day


def in_touch(page: IndexedPage) -> bool:
    """Someone the user is in touch with: a last touch, and neither a pitch nor Left out."""
    top = page.top
    return bool(top.get("last_touch")) and not top.get("pitch") and not top.get("left_out")


def page_for_address(address: str) -> IndexedPage | None:
    """The page holding an email address, phone or other handle; None when no page does."""
    path = pages.page_for_handle(address)
    return pages.indexed(path) if path else None


def name_of(address: str) -> str | None:
    page = page_for_address(address)
    return page.name if page else None


def names_of(addresses: Iterable[str]) -> dict[str, str]:
    """The name on the page of each of `addresses` that has one, by the address as given: one read
    of the index for many addresses."""
    normal = {address: normal_handle(address) for address in addresses}
    held = pages.person_names(set(normal.values()))
    return {address: held[handle] for address, handle in normal.items() if handle in held}


def left_out_pages() -> list[LeftOut]:
    """Everyone Left out, by name."""
    return [left for page in pages.listed("person") if (left := _left_out(page)) is not None]


def left_out_of(addresses: Iterable[str]) -> dict[str, LeftOut]:
    """Each of `addresses` whose page is Left out, by the address as given."""
    found: dict[str, LeftOut] = {}
    for address in addresses:
        page = page_for_address(address)
        left = _left_out(page) if page else None
        if left is not None:
            found[address] = left
    return found


def leave_out(
    address: str,
    *,
    by: LeftOutBy,
    why: str,
    source: str,
    name: str | None = None,
    users_word: str | None = None,
) -> str:
    """Leave the person at `address` out now, making their page when they have none; their page's
    path. Someone already Left out stays as they are. `users_word` is needed for `by="user"`. A
    person the user said to forget gets a page of their address alone, Left out."""
    for _ in range(3):
        holder = pages.page_for_handle(address)
        try:
            if holder is None:
                return _new_left_out(address, by, why, source, name, users_word)
            return _set_left_out(holder, by, why, source, users_word)
        except Refused as refused:
            if "changed since" not in str(refused) and "already exists" not in str(refused):
                raise
            # Changed meanwhile: read it again.
    raise Refused(f"couldn't leave {address} out: their page kept changing")


def deals() -> list[Deal]:
    """Every deal on every company page."""
    found: list[Deal] = []
    for company in pages.listed("company"):
        for deal in cast("list[Mapping[str, Any]]", company.top.get("deals") or []):
            found.append(_deal(company, deal))
    return found


def deal_by_key(key: str) -> Deal | None:
    return next((deal for deal in deals() if deal.key == key), None)


def deals_of(person_path: str) -> list[Deal]:
    """The deals a person is on, or their company's when they're on none by name."""
    every = deals()
    named = [deal for deal in every if person_path in deal.people]
    if named:
        return named
    person = pages.indexed(person_path)
    company = person.top.get("company") if person else None
    return [deal for deal in every if company and deal.company == f"{company}.md"]


def company_people(company: IndexedPage) -> list[IndexedPage]:
    """The person pages at `company`, by name: those naming it as their company, and those on its
    deals naming no company. Someone on its deal whose page names another company works there."""
    own = company.path.removesuffix(".md")
    on_deals = {
        str(person).removesuffix(".md")
        for deal in cast("list[Mapping[str, Any]]", company.top.get("deals") or [])
        for person in cast("list[object]", deal.get("people") or [])
    }
    people: list[IndexedPage] = []
    for person in pages.listed("person"):
        theirs = str(person.top.get("company") or "").removesuffix(".md")
        if theirs == own or (not theirs and person.path.removesuffix(".md") in on_deals):
            people.append(person)
    return people


def first_address(person: IndexedPage) -> str | None:
    """A person's first handle as their page shows it (`normal_handle`), an email before any
    other; None when their page holds none."""
    handles = [normal_handle(str(h)) for h in cast("list[object]", person.top.get("handles") or [])]
    return next((h for h in handles if "@" in h), handles[0] if handles else None)


def open_crm_deals_at(addresses: Iterable[str]) -> list[Deal]:
    """The open deals with a CRM link on the company pages of the people at `addresses`: each
    one's company by their page, else the company page that lists their address's domain."""
    by_domain = {
        str(domain).strip().lower(): company.path
        for company in pages.listed("company")
        for domain in cast("list[object]", company.top.get("domains") or [])
    }
    companies: set[str] = set()
    for address in addresses:
        page = page_for_address(address)
        company = page.top.get("company") if page else None
        if company:
            companies.add(f"{company}.md")
        elif listing := by_domain.get(company_domain(address) or ""):
            companies.add(listing)
    return [deal for deal in deals() if deal.company in companies and deal.open and deal.crm]


@dataclass(frozen=True)
class CrmLink:
    """A page's link to a record in the user's CRM: the page, the deal's key when the link is a
    deal's, the CRM account (`hubspot:4412`), the CRM's word for the record ("contact") and its
    id there, and whose it is (user or teammate)."""

    path: str
    deal: str | None
    account: str
    word: str
    record_id: str
    owner: str


def crm_account(connection: Connection) -> str:
    """How a page names a CRM connection's account: its provider and the CRM's own account id
    (`hubspot:4412`); the connection's id when it has no CRM account."""
    if connection.crm is None:
        return connection.id
    return f"{connection.provider}:{connection.crm.id}"


def accounts_of(connection: Connection) -> frozenset[str]:
    """Each way a page may name this connection's CRM account: as `crm_account` says, or by the
    connection's id."""
    return frozenset({crm_account(connection), connection.id})


def crm_links_of(target: str) -> list[CrmLink]:
    """The CRM links of the page at `target`, or of the deal `target` keys
    (`companies/<slug>.md#<deal name>`)."""
    path, _, deal_name = target.partition("#")
    page = pages.indexed(path)
    if page is None:
        return []
    return [link for link in _crm_links(page) if (link.deal or "").partition("#")[2] == deal_name]


def crm_links_in(accounts: Collection[str]) -> list[CrmLink]:
    """Every page's and deal's link to a record in any of these CRM accounts."""
    return [
        link for page in pages.listed() for link in _crm_links(page) if link.account in accounts
    ]


def link_crm(path: str, crm: Mapping[str, str], *, why: str) -> bool:
    """Write `crm` ({account, record, owner}) as the page's CRM link; whether the page changed."""

    def linked(fields: dict[str, Any]) -> None:
        fields["crm"] = dict(crm)

    return _rewrite(path, linked, why=why)


def crm_person(address: str, *, name: str, crm: Mapping[str, str], why: str) -> str:
    """Link the page holding `address` to `crm`, making a page with only their name, the address
    and the link when none holds it; the page's path."""
    for _ in range(2):
        holder = pages.page_for_handle(address)
        if holder is not None:
            link_crm(holder, crm, why=why)
            return holder
        shown = name.strip() or address.split("@")[0]
        fields: dict[str, Any] = {
            "kind": "person",
            "name": shown,
            "handles": [address],
            "crm": dict(crm),
            "updated": datetime.date.today(),  # noqa: TID251 - written before the clock rule
        }
        path = f"people/{free_slug(_slug(shown) or 'someone')}.md"
        try:
            pages.write(
                [Change(path, with_top_block(fields, f"\n# {shown}\n"))],
                by="atlas",
                why=why,
                from_code=True,
            )
        except Refused as refused:
            if not _stale(refused):
                raise
            continue
        return path
    raise Refused(f"couldn't link {address}'s page: the Rolodex kept changing")


def update_deal(key: str, *, why: str, by: str = "atlas", **fields: object) -> bool:
    """Set these fields of the deal `key` names on its company's page (None removes one), keeping
    the rest, as one change of History by `by` (`user` for the user's own word); whether the page
    changed. A new amount is said in the page's words too, in the same change, wherever they
    state the old one as a sum of money (`rolodex_figures.respelled`), and so are the words of the
    deal's people's pages and the index's lines for them and the company (`_said_again`), so Undo
    puts every one back; no words change when another deal shares the old amount
    (`_amount_shared`), and a page lacking its Uncertainties line keeps its words for the next
    reading while its top block takes the fields. Raises Refused when the page has no such
    deal."""
    path, _, name = key.partition("#")
    # The amount the edit replaced and the one it set, with the deal's currency when it changed.
    replaced: list[tuple[object, object, str | None]] = []
    people: list[str] = []

    def reworded(body: str) -> str:
        said = respelled(body, *replaced[-1]) if replaced else body
        return body if page_checks.uncertainties_problem(path, said, body) else said

    def repeated() -> list[Change]:
        return _said_again(path, people, *replaced[-1]) if replaced else []

    def updated(top: dict[str, Any]) -> None:
        deals = cast("list[object]", top.get("deals") or [])
        deal = next(
            (
                cast("dict[str, Any]", d)
                for d in deals
                if isinstance(d, dict) and cast("dict[str, Any]", d).get("name") == name
            ),
            None,
        )
        if deal is None:
            raise Refused(f"{path} has no deal {name!r}")
        was, was_currency = deal.get("amount"), deal.get("currency")
        for field, value in fields.items():
            if value is None:
                deal.pop(field, None)
            else:
                deal[field] = value
        listed = cast("list[object]", deal.get("people") or [])
        people[:] = dict.fromkeys(f"{p}.md" for p in listed if isinstance(p, str))
        replaced.clear()
        others = [cast("dict[str, Any]", d) for d in deals if d is not deal and isinstance(d, dict)]
        if (
            was is not None
            and deal.get("amount") not in (None, was)
            and not _amount_shared(path, people, others, was)
        ):
            currency = deal.get("currency")
            moved = str(currency) if currency and currency != was_currency else None
            replaced.append((was, deal["amount"], moved))

    return _rewrite(path, updated, why=why, by=by, reword=reworded, more=repeated)


def _amount_shared(
    company: str, people: Sequence[str], others: Sequence[Mapping[str, Any]], was: object
) -> bool:
    """Whether another deal of the company (`others`, on its page) or of the deal's people has
    the amount `was` too, so words stating it can't be told to be this deal's (audit 2026-11-16,
    issue 09: a renewal's new amount rewrote the 2025 contract's equal $40,000)."""
    if not isinstance(was, int | float):
        return False
    elsewhere = [
        deal.amount
        for deal in deals()
        if deal.company != company and set(deal.people) & set(people)
    ]
    on_page = [deal.get("amount") for deal in others]
    return any(
        isinstance(amount, int | float) and float(amount) == float(was)
        for amount in (*on_page, *elsewhere)
    )


def _said_again(
    company: str, people: Sequence[str], was: object, now: object, currency: str | None
) -> list[Change]:
    """The changes that say a deal's new amount where the words of its people's pages and the
    index's lines for them and its company state the old one as money (live 2026-11-07 while the
    Acme pilot was the user's $30,000, Priya's page and the index still said 40,000). A page from
    before the Uncertainties rule, which its writer would refuse new words, is left to its next
    reading."""
    changes: list[Change] = []
    for person in people:
        page = pages.read(person)
        if page is None:
            continue
        _, body = split_page(page.text)
        text = page.text.removesuffix(body) + respelled(body, was, now, currency)
        if text != page.text and not page_checks.uncertainties_problem(person, text, page.text):
            changes.append(Change(person, text, page.version))
    index = pages.read(INDEX)
    if index is not None:
        lines = index.text.splitlines(keepends=True)
        listed = {company, *people}
        text = "".join(
            respelled(line, was, now, currency) if index_entry(line) in listed else line
            for line in lines
        )
        if text != index.text:
            changes.append(Change(INDEX, text, index.version))
    return changes


def rep_addresses(database: sqlite3.Connection) -> frozenset[str]:
    """Every address that is the user, lowercase (`own_addresses.of_the_user`)."""
    return own_addresses.of_the_user(database)


def outside(address: str, rep: frozenset[str]) -> bool:
    """Whether `address` is someone outside the user's company: not one of the user's own
    addresses (`rep`, from `rep_addresses`), not at their company's domain, and not a colleague
    by their page."""
    address = address.strip().lower()
    if address in rep:
        return False
    domain = company_domain(address)
    if domain is not None and domain in {company_domain(own) for own in rep}:
        return False
    page = page_for_address(address)
    return not (page and page.top.get("colleague") is True)


def _left_out(page: IndexedPage) -> LeftOut | None:
    value = page.top.get("left_out")
    if not isinstance(value, dict):
        return None
    left = cast("Mapping[str, Any]", value)
    by: LeftOutBy = "user" if left.get("by") == "user" else "them"
    handles = tuple(str(h) for h in cast("list[object]", page.top.get("handles") or []))
    why = left.get("why")
    return LeftOut(
        page.path,
        page.name,
        by,
        str(why) if why else None,
        str(left.get("source", "")),
        tuple(normal_handle(h) for h in handles),
    )


def _deal(company: IndexedPage, deal: Mapping[str, Any]) -> Deal:
    amount = deal.get("amount")
    people = cast("list[object]", deal.get("people") or [])
    crm = deal.get("crm")
    return Deal(
        key=f"{company.path}#{deal.get('name', '')}",
        company=company.path,
        company_name=company.name,
        name=str(deal.get("name", "")),
        stage=str(deal.get("stage", "")),
        crm_stage=_text(deal.get("crm_stage")),
        amount=float(amount) if isinstance(amount, int | float) else None,
        currency=_text(deal.get("currency")),
        close=_text(deal.get("close")),
        next_step=_text(deal.get("next_step")),
        people=tuple(f"{p}.md" for p in people if isinstance(p, str)),
        crm=cast("Mapping[str, str]", crm) if isinstance(crm, dict) else None,
        source=_text(deal.get("source")),
        page=f"{page}.md" if isinstance(page := deal.get("page"), str) else None,
    )


def _crm_links(page: IndexedPage) -> list[CrmLink]:
    found: list[CrmLink] = []
    own = _crm_link(page.path, None, page.top.get("crm"))
    if own is not None:
        found.append(own)
    for deal in cast("list[Mapping[str, Any]]", page.top.get("deals") or []):
        key = f"{page.path}#{deal.get('name', '')}"
        link = _crm_link(page.path, key, deal.get("crm"))
        if link is not None:
            found.append(link)
    return found


def _crm_link(path: str, deal: str | None, value: object) -> CrmLink | None:
    if not isinstance(value, dict):
        return None
    crm = cast("Mapping[str, Any]", value)
    word, _, record_id = str(crm.get("record", "")).rpartition(":")
    return CrmLink(
        path,
        deal,
        str(crm.get("account", "")),
        word.strip().lower(),
        record_id.strip(),
        str(crm.get("owner", "")),
    )


def _rewrite(
    path: str,
    edit: Callable[[dict[str, Any]], None],
    *,
    why: str,
    by: str = "atlas",
    again: bool = True,
    reword: Callable[[str], str] | None = None,
    more: Callable[[], list[Change]] | None = None,
) -> bool:
    """Apply `edit` to the page's top block, and `reword` to its words once `edit` has run, and
    write it with the other files `more` then changes, as one change, read again and redone once
    when one changed meanwhile; whether the page changed."""
    page = pages.read(path)
    if page is None:
        raise Refused(f"{path} is gone")
    raw, body = split_page(page.text)
    fields = cast("dict[str, Any]", top_fields(raw or "") or {})
    before = copy.deepcopy(fields)
    edit(fields)
    if fields == before:
        return False
    fields["updated"] = datetime.date.today()  # noqa: TID251 - written before the clock rule
    body = reword(body) if reword else body
    try:
        written = Change(path, with_top_block(fields, body), page.version)
        pages.write([written, *(more() if more else [])], by=by, why=why)
    except Refused as refused:
        if not (again and _stale(refused)):
            raise
        return _rewrite(path, edit, why=why, by=by, again=False, reword=reword, more=more)
    return True


def _stale(refused: Refused) -> bool:
    return any(words in str(refused) for words in ("changed since", "already exists"))


def _set_left_out(path: str, by: LeftOutBy, why: str, source: str, users_word: str | None) -> str:
    page = pages.read(path)
    if page is None or page.top is None:
        raise Refused(f"{path} is gone")
    if page.top.left_out is not None:
        return path
    raw, body = split_page(page.text)
    fields = cast("dict[str, Any]", top_fields(raw or "") or {})
    fields["left_out"] = {"by": by, "source": source, "why": why}
    fields["updated"] = datetime.date.today()  # noqa: TID251 - written before the clock rule
    text = with_top_block(fields, body)
    pages.write(
        [Change(path, text, page.version)],
        by="atlas" if by == "them" else "user",
        why=f"Left out: {why}",
        users_word=users_word,
    )
    return path


def _new_left_out(
    address: str,
    by: LeftOutBy,
    why: str,
    source: str,
    name: str | None,
    users_word: str | None,
) -> str:
    left_out = {"by": by, "source": source, "why": why}
    shown = name or address.split("@")[0]
    fields: dict[str, Any] = {
        "kind": "person",
        "name": shown,
        "handles": [address],
        "left_out": left_out,
        "updated": datetime.date.today(),  # noqa: TID251 - written before the clock rule
    }
    path = f"people/{free_slug(_slug(shown) or 'someone')}.md"
    text = with_top_block(fields, f"\n# {shown}\n\nLeft out: {why}\n")
    if _brings_back(address, path, text):
        # Someone the user said to forget, at this address or by this name, keeps only their
        # address, Left out, so the opt-out is never refused
        # (docs/adr/2026-10-25-a-forgotten-person-stays-forgotten.md).
        path = f"people/{free_slug(_slug(address) or 'someone')}.md"
        text = rolodex_forgotten.left_out_record([address], left_out)
    pages.write(
        [Change(path, text)],
        by="atlas" if by == "them" else "user",
        why=f"Left out: {why}",
        users_word=users_word,
        from_code=True,
    )
    return path


def _brings_back(address: str, path: str, text: str) -> bool:
    """Whether a new page `text` for `address` would bring back someone the user said to forget:
    the address is theirs, or the page goes by their name."""
    with closing(db.open_database()) as database:
        if rolodex_forgotten.is_forgotten(database, address):
            return True
        try:
            top = parse_top_block(text, path)
        except TopBlockProblem:
            return False  # The write names the problem.
        return bool(rolodex_forgotten.brought_back(database, top, ()).refused)


def with_top_block(fields: Mapping[str, Any], body: str) -> str:
    """A page's text: `fields` as its top block, then `body`."""
    top = yaml.safe_dump(dict(fields), sort_keys=False, allow_unicode=True)
    return f"---\n{top}---\n{body}"


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def free_slug(slug: str) -> str:
    """`slug`, or with -2, -3… after it, so no person page has it yet."""
    taken = {page.path for page in pages.listed("person")}
    candidate, n = slug, 2
    while f"people/{candidate}.md" in taken:
        candidate, n = f"{slug}-{n}", n + 1
    return candidate


def _text(value: object) -> str | None:
    return None if value is None else str(value)
