"""Routines Atlas suggests: a fixed catalogue, each of one work area and with an evidence check over
the user's own work (the Rolodex's pages and deals, the calendar Atlas read, their connections and
routines, the pages their routines watch, the Open items) that returns what it found (one
sentence, the Rolodex pages it names and what is at stake, the worth of the deals behind it), or
nothing. A suggestion shows only while its evidence holds, no equivalent routine exists and the
user hasn't dismissed it in the last 30 days. No network and no model."""

import datetime
import re
import sqlite3
from dataclasses import dataclass
from typing import Any, cast

from atlas.apps_crm import CRM_APPS
from atlas.config import FINANCE_SWITCHES, finance_switched_on
from atlas.store import (
    rolodex_pages,
    routine_suggestions_calendar,
    routine_suggestions_tracked,
    routines,
    worth,
)
from atlas.store.connections import PROVIDER_NAMES, list_connections
from atlas.store.db import transaction
from atlas.store.rolodex_page_index import IndexedPage
from atlas.store.rolodex_people import (
    Deal,
    deals,
    last_in_touch,
    people_on,
)
from atlas.store.routine_suggestion_found import (
    Check,
    Found,
    Subject,
    counted,
    largest,
    listed,
    named_at_work,
    people_worth,
    subjects_of,
    user_day,
)
from atlas.store.worth import Worth
from atlas.work_areas import WorkArea

_DAY = 86_400.0
DISMISSED_DAYS = 30
_WAITING_FROM_DAYS = 1
_WAITING_UNTIL_DAYS = 14
_QUIET_DAYS = 12
_OWED_AT_LEAST = 2
# A client is due a check-in once this many days passed since the two of you were in touch.
_CHECK_IN_DAYS = 30
_AT_WORK: frozenset[str | None] = frozenset(
    {"client", "prospect", "partner", "investor", "advisor"}
)
# Who may be waiting on a reply the user owes: those, and the people no one labelled yet (no
# relationship, or "unsure"), who are most of a first week's mail.
_MAY_BE_OWED = _AT_WORK | {None, "unsure"}
CRMS = frozenset({"hubspot", "salesforce", "pipedrive", *(app.id for app in CRM_APPS)})
_MAIL = frozenset({"google", "microsoft"})
CLOSING_DAYS = 60
# Every finance provider but Link, which pays and holds no books.
_MONEY_APPS = frozenset(FINANCE_SWITCHES) - {"link"}


@dataclass(frozen=True)
class Template:
    id: str
    # The area of the user's business its routine works in: its runs are placed there.
    area: WorkArea
    name: str
    what: str
    cadence: str
    # A cron schedule in the user's time zone; None when Add switches on the built-in `turns_on`.
    schedule: str | None
    instruction: str
    turns_on: str | None
    check: Check


@dataclass(frozen=True)
class Suggestion:
    template: Template
    evidence: str
    subjects: tuple[Subject, ...]
    figure: Worth | None


def _days_since(page: IndexedPage, now: float) -> int | None:
    touched = page.top.get("last_touch")
    try:
        day = datetime.date.fromisoformat(str(touched)[:10]) if touched else None
    except ValueError:
        return None
    return (user_day(now) - day).days if day else None


def _working_with(page: IndexedPage, relationships: frozenset[str | None] = _AT_WORK) -> bool:
    top = page.top
    return (
        top.get("relationship") in relationships
        and top.get("colleague") is not True
        and top.get("pitch") is not True
        and not top.get("left_out")
    )


def _deals_gone_cold(database: sqlite3.Connection, now: float) -> Found | None:
    people = rolodex_pages.listed("person")
    quiet: list[tuple[Deal, IndexedPage, int]] = []
    for deal in deals():
        touched = last_in_touch(deal, people) if deal.open else None
        if touched is None:
            continue
        last, day = touched
        days = (user_day(now) - day).days
        if days >= _QUIET_DAYS:
            quiet.append((deal, last, days))
    if not quiet:
        return None
    ranked = sorted(quiet, key=lambda q: -q[2])
    subjects = subjects_of(who for _, who, _ in ranked)
    figure = largest(worth.worth_of_deal(deal.key) for deal, _, _ in ranked)
    if len(ranked) == 1:
        deal, who, days = ranked[0]
        return Found(
            f"{deal.name} has gone quiet: you and {who.name} were last in touch {days} days ago.",
            subjects,
            figure,
        )
    named = [f"{deal.name} ({who.name}, {days} days)" for deal, who, days in ranked[:2]]
    more = len(ranked) - len(named)
    return Found(
        f"{len(ranked)} open deals have gone quiet: "
        + listed([*named, *([counted(more, "more", "more")] if more else [])])
        + ".",
        subjects,
        figure,
    )


def _replies_i_owe(database: sqlite3.Connection, now: float) -> Found | None:
    people = [p for p in rolodex_pages.listed("person") if not p.top.get("left_out")]
    waiting = sorted(
        (
            (days, p)
            for p in people
            if _working_with(p, _MAY_BE_OWED)
            and p.top.get("waiting_on_user") is True
            and (days := _days_since(p, now)) is not None
            and _WAITING_FROM_DAYS <= days <= _WAITING_UNTIL_DAYS
        ),
        key=lambda pair: -pair[0],
    )
    promisers = [
        (p, owed_here)
        for p in people
        if (
            owed_here := sum(
                1
                for owed in cast("list[Any]", p.top.get("owes") or [])
                if isinstance(owed, dict) and cast("dict[str, Any]", owed).get("who") == "user"
            )
        )
    ]
    promised = sum(owed_here for _, owed_here in promisers)
    if len(waiting) + promised < _OWED_AT_LEAST:
        return None
    parts: list[str] = []
    if len(waiting) == 1:
        days, first = waiting[0]
        parts.append(
            f"{named_at_work(first)} has waited {counted(days, 'day', 'days')} for your reply"
        )
    elif waiting:
        days, first = waiting[0]
        parts.append(
            f"{len(waiting)} people are waiting on your reply, {named_at_work(first)} the"
            f" longest ({counted(days, 'day', 'days')})"
        )
    if promised:
        verb = "is" if promised == 1 else "are"
        parts.append(f"{counted(promised, 'thing', 'things')} you promised {verb} still open")
    sentence = ", and ".join(parts)
    owed_to = [*(p for _, p in waiting), *(p for p, _ in promisers)]
    return Found(
        sentence[0].upper() + sentence[1:] + ".", subjects_of(owed_to), people_worth(owed_to)
    )


def _customer_check_ins(database: sqlite3.Connection, now: float) -> Found | None:
    """The user's clients last in touch `_CHECK_IN_DAYS` or more ago, longest quiet first, and
    the largest open deal any of them is on."""
    quiet = sorted(
        (
            (days, p)
            for p in rolodex_pages.listed("person")
            if _working_with(p, frozenset({"client"}))
            and (days := _days_since(p, now)) is not None
            and days >= _CHECK_IN_DAYS
        ),
        key=lambda pair: -pair[0],
    )
    if not quiet:
        return None
    clients = [p for _, p in quiet]
    if len(quiet) == 1:
        days, first = quiet[0]
        return Found(
            f"You haven't been in touch with {named_at_work(first)}, a client, for"
            f" {counted(days, 'day', 'days')}.",
            subjects_of(clients),
            people_worth(clients),
        )
    named = [f"{named_at_work(p)} ({days} days)" for days, p in quiet[:2]]
    more = len(quiet) - len(named)
    return Found(
        f"{len(quiet)} clients haven't heard from you in {_CHECK_IN_DAYS} days or more: "
        + listed([*named, *([counted(more, "more", "more")] if more else [])])
        + ".",
        subjects_of(clients),
        people_worth(clients),
    )


def _connected(database: sqlite3.Connection, providers: frozenset[str]) -> str | None:
    found = next(
        (
            c
            for c in sorted(list_connections(database), key=lambda c: c.connected_at)
            if c.provider in providers and c.state == "connected"
        ),
        None,
    )
    return PROVIDER_NAMES.get(found.provider, found.provider) if found else None


def _weekly_pipeline_read(database: sqlite3.Connection, now: float) -> Found | None:
    crm = _connected(database, CRMS)
    if crm is None:
        return None
    open_deals = sum(1 for deal in deals() if deal.open)
    if not open_deals:
        return None
    held = counted(open_deals, "open deal", "open deals")
    return Found(f"{crm} is connected and your Rolodex holds {held}.")


def _ready_recordings(database: sqlite3.Connection) -> int:
    row = database.execute("SELECT COUNT(*) FROM recordings WHERE state = 'ready'").fetchone()
    return int(row[0]) if row else 0


def _stage_gate_deal_audit(database: sqlite3.Connection, now: float) -> Found | None:
    crm = _connected(database, CRMS)
    if crm is None:
        return None
    open_deals = [deal for deal in deals() if deal.open]
    if not open_deals or _ready_recordings(database) == 0:
        return None
    held = counted(len(open_deals), "open deal", "open deals")
    return Found(
        f"{crm} is connected with {held} and call transcripts ready to audit stage criteria."
    )


def _call_promise_tracker(database: sqlite3.Connection, now: float) -> Found | None:
    open_deals = [deal for deal in deals() if deal.open]
    ready = _ready_recordings(database)
    if not open_deals or ready == 0:
        return None
    calls = counted(ready, "recorded call", "recorded calls")
    return Found(f"You have {calls} alongside open deals to check for unkept follow-up promises.")


def _named_some(companies: list[IndexedPage]) -> str:
    more = len(companies) - 2
    names = [c.name for c in companies[:2]]
    return listed([*names, *([counted(more, "more", "more")] if more > 0 else [])])


def _companies_with(relationships: frozenset[str]) -> list[IndexedPage]:
    with_deals = {deal.company for deal in deals() if deal.open}
    return [
        c
        for c in rolodex_pages.listed("company")
        if c.path in with_deals or c.top.get("relationship") in relationships
    ]


def _overnight_prospecting(database: sqlite3.Connection, now: float) -> Found | None:
    mail = _connected(database, _MAIL)
    customers = _companies_with(frozenset({"client"}))
    if mail is None or not customers:
        return None
    return Found(
        f"You have open deals or clients at {_named_some(customers)}, and {mail} is connected"
        " for the drafts.",
        subjects_of(customers[:2]),
    )


def _account_news(database: sqlite3.Connection, now: float) -> Found | None:
    accounts = _companies_with(frozenset({"client"}))
    if not accounts:
        return None
    return Found(
        f"You have open deals or clients at {_named_some(accounts)}.", subjects_of(accounts[:2])
    )


def _companies_to_contact(database: sqlite3.Connection, now: float) -> Found | None:
    companies = _companies_with(frozenset({"client", "prospect"}))
    if not companies:
        return None
    return Found(
        f"You have open deals, clients or prospects at {_named_some(companies)}.",
        subjects_of(companies[:2]),
    )


def _closes_in(deal: Deal, today: datetime.date) -> int | None:
    return (deal.close - today).days if deal.close else None


def _day_words(day: datetime.date) -> str:
    return f"{day.day} {day:%B}"


def _renewals_closing_soon(database: sqlite3.Connection, now: float) -> Found | None:
    """Open Save deals (a renewal, retention, or a deal with a customer won before) whose close
    date is today or up to `CLOSING_DAYS` ahead, soonest first, with their people and the largest
    one's worth."""
    today = user_day(now)
    every = deals()
    people = rolodex_pages.listed("person")
    closing = sorted(
        (
            (days, deal)
            for deal in every
            if deal.open
            and worth.book_of_deal(deal, every) == "save"
            and (days := _closes_in(deal, today)) is not None
            and 0 <= days <= CLOSING_DAYS
        ),
        key=lambda pair: pair[0],
    )
    if not closing:
        return None
    subjects = subjects_of(p for _, deal in closing for p in people_on(deal, people))
    figure = largest(worth.worth_of_deal(deal.key) for _, deal in closing)
    if len(closing) == 1:
        days, deal = closing[0]
        close = today + datetime.timedelta(days=days)
        when = (
            "today" if days == 0 else f"on {_day_words(close)}, in {counted(days, 'day', 'days')}"
        )
        return Found(f"{deal.name} closes {when}.", subjects, figure)
    named = [f"{deal.name} in {counted(days, 'day', 'days')}" for days, deal in closing[:2]]
    more = len(closing) - len(named)
    return Found(
        f"{len(closing)} renewals close in the next {CLOSING_DAYS} days: "
        + listed([*named, *([counted(more, "more", "more")] if more else [])])
        + ".",
        subjects,
        figure,
    )


def _routines_text(database: sqlite3.Connection) -> list[str]:
    rows = database.execute(
        "SELECT name, instruction FROM routines WHERE deleted = 0 AND id NOT LIKE 'brief:%'"
    ).fetchall()
    return [f"{name}\n{instruction}" for name, instruction in rows]


def _weekly_money_read(database: sqlite3.Connection, now: float) -> Found | None:
    texts = _routines_text(database)
    unread = [
        name
        for name in _all_connected(database, _MONEY_APPS)
        if not any(_names(text, name) for text in texts)
    ]
    if not unread:
        return None
    if len(unread) == 1:
        return Found(f"{unread[0]} is connected, and none of your routines reads it.")
    return Found(f"{listed(unread)} are connected, and none of your routines reads them.")


def _all_connected(database: sqlite3.Connection, providers: frozenset[str]) -> list[str]:
    found = [
        PROVIDER_NAMES.get(c.provider, c.provider)
        for c in sorted(list_connections(database), key=lambda c: c.connected_at)
        if c.provider in providers and c.state == "connected" and finance_switched_on(c.provider)
    ]
    return list(dict.fromkeys(found))


def _names(text: str, app: str) -> bool:
    return re.search(rf"(?<![\w-]){re.escape(app)}(?![\w-])", text) is not None


CATALOGUE: tuple[Template, ...] = (
    Template(
        id="deals-gone-cold",
        area="sales",
        name="Deals gone cold",
        what="finds the open deals whose people went quiet and drafts a check-in for each",
        cadence="every Monday at 9 am",
        schedule="0 9 * * 1",
        instruction=(
            "Look through my open deals in the Rolodex for people who have gone quiet: twelve"
            " days or more since we last wrote, after we had both written. Order them by the deal's"
            " amount in the Rolodex and show each amount as potential Grow. For each, read the"
            " latest thread and check what's already planned (a meeting, a follow-up already"
            " waiting, a date they said they'd come back by). Where a check-in would help, draft"
            " a short, specific email from me that picks up where we left off, starting with the"
            " biggest; where it wouldn't, say why in one line. Send nothing to anyone yourself.\n"
            "The list comes to me as this routine's result, and each draft waits on Approvals"
            " for my review. When no open deal has gone quiet, finish quietly without telling me."
        ),
        turns_on=None,
        check=_deals_gone_cold,
    ),
    Template(
        id="replies-i-owe",
        area="sales",
        name="Replies I owe",
        what="lists who is waiting on your reply and what you promised, with a draft for each",
        cadence="every weekday at 8 am",
        schedule="0 8 * * 1-5",
        instruction=(
            "Find the people I work with who wrote to me last, by email or in a Slack thread,"
            " and are still waiting on my reply, and the promises I made that are still open."
            " Skip any I've already handled elsewhere or that already have a draft waiting. For"
            " each, say who it's from, what they asked for and how long they've waited, most"
            " urgent first, and draft the reply or follow-through from me where they wrote. List"
            " them in one short note, and send nothing to anyone yourself.\n"
            "The note comes to me as this routine's result, and each draft waits on Approvals"
            " for my review. When no one is waiting on me and nothing I promised is open, finish"
            " quietly without telling me."
        ),
        turns_on=None,
        check=_replies_i_owe,
    ),
    Template(
        id="customer-check-ins",
        area="sales",
        name="Customer check-ins",
        what="lists the customers you haven't talked to in a month, most valuable first, with a"
        " reason to reach out to each",
        cadence="on the 1st of every month at 9 am",
        schedule="0 9 1 * *",
        instruction=(
            "List the customers I haven't talked to in 30 days or more, most valuable first. For"
            " each, say when we last spoke and what about, any open deal or renewal date coming"
            " up, and one good reason to reach out now.\n"
            "The list comes to me as this routine's result. When I've talked to every customer"
            " in the last 30 days, finish quietly without telling me."
        ),
        turns_on=None,
        check=_customer_check_ins,
    ),
    Template(
        id="brief-before-meetings",
        area="operations",
        name="Brief before every external meeting",
        what="turns pre-meeting briefs back on: who you're meeting, the deal and what to ask",
        cadence="the day before a first outside meeting, an hour before the rest",
        schedule=None,
        instruction="",
        turns_on="brief:pre",
        check=routine_suggestions_calendar.brief_before_meetings,
    ),
    Template(
        id="week-ahead",
        area="operations",
        name="Week ahead",
        what="lays out your coming week each Sunday: who you're meeting, what falls due and the"
        " days with no time to prepare",
        cadence="every Sunday at 6 pm",
        schedule="0 18 * * 0",
        instruction=(
            "Lay out my coming week day by day: each meeting and who it's with, deadlines and"
            " follow-ups that fall due, deals expected to close, and anything already overdue."
            " Flag clashing meetings and days with no time to prepare.\n"
            "The plan comes to me as this routine's result. When the coming week has nothing on"
            " it, send me one line saying so."
        ),
        turns_on=None,
        check=routine_suggestions_calendar.week_ahead,
    ),
    Template(
        id="weekly-pipeline-read",
        area="sales",
        name="Weekly pipeline read",
        what="reads your open deals: what moved, what stalled and what each needs next week",
        cadence="every Friday at 4 pm",
        schedule="0 16 * * 5",
        instruction=(
            "Read my open deals in my connected CRM and in the Rolodex. Write a short pipeline"
            " read: what moved this week, what stalled, the deals closing soonest, and the one"
            " thing each needs from me next week. Read only; draft nothing.\n"
            "The read comes to me as this routine's result. When no open deal moved, stalled or"
            " comes due, send me one line saying so."
        ),
        turns_on=None,
        check=_weekly_pipeline_read,
    ),
    Template(
        id="stage-gate-deal-audit",
        area="sales",
        name="Stage-gate deal audit",
        what="audits open deal stages against call transcripts and proposes CRM updates for"
        " your yes",
        cadence="every Friday at 3 pm",
        schedule="0 15 * * 5",
        instruction=(
            "Audit my open deals against recent call recordings and transcripts. For each open"
            " deal with calls since its last stage change, check whether the evidence supports its"
            " current stage using verbatim quotes and timestamps, and give a Promote, Close, or"
            " Insufficient Data readout. Propose any CRM stage or next-step updates as approval"
            " cards for my yes; never change CRM fields on your own.\n"
            "The scorecard comes to me as this routine's result. When no open deal has new call"
            " evidence, finish quietly without telling me."
        ),
        turns_on=None,
        check=_stage_gate_deal_audit,
    ),
    Template(
        id="call-promise-tracker",
        area="sales",
        name="Call promise tracker",
        what="catches follow-ups promised on sales calls and drafts the missing notes for your yes",
        cadence="every weekday at 5 pm",
        schedule="0 17 * * 1-5",
        instruction=(
            "Review my sales call transcripts from the past 7 days and list every explicit"
            " commitment I made to a buyer (decks, pricing scopes, security docs, introductions,"
            " or follow-up times). Cross-check my sent mail and open tasks so you skip anything"
            " already delivered. For each open promise, draft the short follow-up email for my"
            " review without inventing attachments, dates, or discount authority. Send nothing on"
            " your own.\n"
            "The list comes to me as this routine's result, and each draft waits on Approvals."
            " When every call promise is already handled, finish quietly without telling me."
        ),
        turns_on=None,
        check=_call_promise_tracker,
    ),
    Template(
        id="overnight-prospecting",
        area="sales",
        name="Overnight prospecting",
        what="finds new people to reach out to while you sleep, with a draft email for each",
        cadence="every weekday at 3 am",
        schedule="0 3 * * 1-5",
        instruction=(
            "While I sleep, find new people worth reaching out to who look like the customers I"
            " already sell to: my clients and open deals in the Rolodex, and in my CRM if one is"
            " connected."
            " Skip anyone already in the Rolodex or my CRM, anyone I've left out and anyone I've"
            " written to before. Research each one: their role, their company and one recent,"
            " specific reason to write now, with its source. Draft a short first email from me to"
            " each, built on that reason, so the drafts are ready by morning. Send nothing to"
            " anyone yourself.\n"
            "The list comes to me as this routine's result, and each draft waits for my review."
            " When you find no one new worth writing to, finish quietly without telling me."
        ),
        turns_on=None,
        check=_overnight_prospecting,
    ),
    Template(
        id="account-news",
        area="sales",
        name="Account news",
        what="checks your key accounts for new posts by their leaders, talks and company news",
        cadence="every Monday at 7 am",
        schedule="0 7 * * 1",
        instruction=(
            "Check my key accounts, the companies where I have an open deal or that are my"
            " clients, for anything new since the last run: posts by their leaders, talks they"
            " gave, and company news such as funding, launches, leadership changes or hiring for"
            " a new initiative. Keep only items published since the last run, each with its"
            " date, its source link and one line on what it means for our work with them, grouped"
            " by account, newest first. Read only; draft nothing.\n"
            "The news comes to me as this routine's result. When nothing is new at any of my"
            " accounts, finish quietly without telling me."
        ),
        turns_on=None,
        check=_account_news,
    ),
    Template(
        id="manager-one-on-one-prep",
        area="operations",
        name="Manager 1:1 prep",
        what="preps your 1:1 with your manager: what changed in your deals and what you promised",
        cadence="every weekday at 7 am",
        schedule="0 7 * * 1-5",
        instruction=(
            "Check whether I have my regular one-on-one with my manager today. If I do, prepare"
            " me for it: what changed in my deals since our last one-on-one (moved, stalled, won,"
            " lost or new), and what I promised my manager last time, with where each promise"
            " stands now. Read only; draft nothing.\n"
            "The prep comes to me as this routine's result. When I have no one-on-one with my"
            " manager today, finish quietly without telling me."
        ),
        turns_on=None,
        check=routine_suggestions_calendar.manager_one_on_one_prep,
    ),
    Template(
        id="companies-to-contact",
        area="sales",
        name="Companies to contact this week",
        what="ranks the companies most worth contacting this week, with why for each",
        cadence="every Monday at 8 am",
        schedule="0 8 * * 1",
        instruction=(
            "Rank the companies most worth contacting this week, from the Rolodex and my CRM if"
            " one is connected: accounts with fresh news or buying signals, deals that need a"
            " push, and good-fit companies we haven't talked to lately. For each, give one line on"
            " why now, with its source, and who to contact there. Read only; draft nothing.\n"
            "The ranked list comes to me as this routine's result. When no company stands out"
            " this week, send me one line saying so."
        ),
        turns_on=None,
        check=_companies_to_contact,
    ),
    Template(
        id="renewals-closing-soon",
        area="finance",
        name="Renewals closing soon",
        what="watches the renewals closing in the next two months and what each still needs",
        cadence="every Monday at 10 am",
        schedule="0 10 * * 1",
        instruction=(
            "Look through my open renewals and other deals that keep an existing customer, in the"
            " Rolodex and in my CRM if one is connected, for those closing in the next 60 days."
            " For each, read the latest thread and check where it stands: whether the customer"
            " has confirmed, what is still open (pricing, paperwork, a signer, a meeting) and the"
            " date it closes. Order them by the deal's amount in the Rolodex and show each amount"
            " as potential Save. Where one needs a push, draft a short, specific email from me"
            " that moves it on; where it doesn't, say why in one line. Send nothing to anyone"
            " yourself.\n"
            "The list comes to me as this routine's result, and each draft waits on Approvals"
            " for my review. When no renewal closes in the next 60 days, finish quietly without"
            " telling me."
        ),
        turns_on=None,
        check=_renewals_closing_soon,
    ),
    Template(
        id="weekly-money-read",
        area="finance",
        name="Weekly money read",
        what="reads your money app each week: money in and out, new spend and bills coming due",
        cadence="every Friday at 3 pm",
        schedule="0 15 * * 5",
        instruction=(
            "Read my connected money apps for the week that ended: money in and money out, the"
            " balance where the app shows one, spend that is new or went up (a new vendor, a"
            " subscription that renewed or rose), and bills or invoices coming due in the next"
            " two weeks, each with its amount and date. Write a short money read: what changed"
            " and the one or two things worth my attention. Read only; change nothing and pay"
            " nothing.\n"
            "The read comes to me as this routine's result. When nothing changed and nothing"
            " comes due, send me one line saying so."
        ),
        turns_on=None,
        check=_weekly_money_read,
    ),
    Template(
        id="weekly-competitor-brief",
        area="marketing",
        name="Weekly competitor brief",
        what="reads your competitors' sites each week: what changed in their pricing, offers and"
        " launches, and what it means for you",
        cadence="every Monday at 8 am",
        schedule="0 8 * * 1",
        instruction=(
            "Read the sites of the companies I've called competitors in the Rolodex: their home,"
            " pricing and main product pages, and anything they launched or announced since the"
            " last run. Say what changed (prices, plans, offers, launches, messaging), each with"
            " its link and the date you saw it, one competitor at a time, and one or two lines on"
            " what it means for us. Read only; draft nothing.\n"
            "The brief comes to me as this routine's result. When nothing changed at any"
            " competitor, finish quietly without telling me."
        ),
        turns_on=None,
        check=routine_suggestions_tracked.weekly_competitor_brief,
    ),
    Template(
        id="overdue-tasks",
        area="operations",
        name="Overdue tasks",
        what="goes through what's past its deadline each weekday: chases what others owe you and"
        " drafts what you owe",
        cadence="every weekday at 9 am",
        schedule="0 9 * * 1-5",
        instruction=(
            "Go through what is past its deadline: the things you're keeping track of for me, and"
            " the overdue tasks assigned to me in my connected project apps. For each, say what it"
            " is, whose move it is and how late it is, most overdue first. Where someone owes me,"
            " draft a short, friendly nudge from me; where I owe it, draft it where you can, or"
            " name the one next step. Send nothing to anyone yourself.\n"
            "The list comes to me as this routine's result, and each draft waits on Approvals"
            " for my review. When nothing is overdue, finish quietly without telling me."
        ),
        turns_on=None,
        check=routine_suggestions_tracked.overdue_tasks,
    ),
)


def template(suggestion_id: str) -> Template | None:
    return next((t for t in CATALOGUE if t.id == suggestion_id), None)


def held(database: sqlite3.Connection, suggestion: Template) -> bool:
    """An equivalent routine exists: the built-in it turns on is on, the routine its Add saved is
    still there, or one of the user's own goes by its name."""
    if suggestion.turns_on:
        brief = routines.find(database, suggestion.turns_on)
        return brief is None or (brief.enabled and not brief.deleted)
    return (
        database.execute(
            "SELECT 1 FROM routines WHERE deleted = 0 AND (lower(name) = lower(?) OR id ="
            " (SELECT routine_id FROM routine_suggestions WHERE id = ?))",
            (suggestion.name, suggestion.id),
        ).fetchone()
        is not None
    )


def suggestions(
    database: sqlite3.Connection, *, now: float, area: WorkArea | None = None
) -> list[Suggestion]:
    """The catalogue's suggestions whose evidence holds now, in catalogue order: `area`'s only,
    when given."""
    dismissed = {
        row[0]
        for row in database.execute(
            "SELECT id FROM routine_suggestions WHERE dismissed_at > ?",
            (now - DISMISSED_DAYS * _DAY,),
        )
    }
    found: list[Suggestion] = []
    for each in CATALOGUE:
        if area is not None and each.area != area:
            continue
        if each.id in dismissed or held(database, each):
            continue
        if what := each.check(database, now):
            found.append(Suggestion(each, what.evidence, what.subjects, what.figure))
    return found


def dismiss(database: sqlite3.Connection, suggestion_id: str, *, now: float) -> None:
    with transaction(database):
        database.execute(
            "INSERT INTO routine_suggestions (id, dismissed_at) VALUES (?, ?)"
            " ON CONFLICT (id) DO UPDATE SET dismissed_at = excluded.dismissed_at",
            (suggestion_id, now),
        )


def restore(database: sqlite3.Connection, suggestion_id: str) -> None:
    with transaction(database):
        database.execute(
            "UPDATE routine_suggestions SET dismissed_at = NULL WHERE id = ?", (suggestion_id,)
        )


def area_of_added(database: sqlite3.Connection, routine_id: str) -> WorkArea | None:
    """The area of the suggestion whose Add saved the routine `routine_id`; None for a routine
    no suggestion saved."""
    row = database.execute(
        "SELECT id FROM routine_suggestions WHERE routine_id = ?", (routine_id,)
    ).fetchone()
    suggestion = template(row[0]) if row else None
    return suggestion.area if suggestion else None


def added(database: sqlite3.Connection, suggestion_id: str, routine_id: str) -> None:
    """Record the routine a suggestion's Add saved, which stands for it from then on."""
    with transaction(database):
        database.execute(
            "INSERT INTO routine_suggestions (id, routine_id) VALUES (?, ?)"
            " ON CONFLICT (id) DO UPDATE SET routine_id = excluded.routine_id,"
            " dismissed_at = NULL",
            (suggestion_id, routine_id),
        )
