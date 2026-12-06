"""`FindProspectCompanies` and `FindProspects` (chat and its Subagents): Atlas finds companies,
and the people at them, itself, on Esoteria's Blitz key (`integrations.blitz`), inside an accepted
Sales quote (`atlas_lookup_gate`); asked for more than the quote's line has room for, a search
finds that much and says the rest needs a new quote. Companies are searched by industry, size,
headquarters, funding, revenue and keywords, or by who is hiring for which jobs, and kept as a
company list; people are searched by title, level, department and place at a company list's
companies (or at companies the filters match, or anywhere), and kept as a prospect list whose
source is Blitz, the way Apollo's people are kept, so every later step reads it the same. Each
page is charged the records Blitz counted; a search finding nothing is free. Atlas's supplier is
never named."""

import json
from collections.abc import Awaitable, Callable
from typing import Any

from atlas import config
from atlas.approvals.sales_quotes import Covering, dollars
from atlas.integrations.blitz import PROVIDER, Blitz, lookups_configured
from atlas.integrations.blitz_search import (
    PAGE,
    Company,
    CompanyFilters,
    Hiring,
    Page,
    PeopleFilters,
    Person,
)
from atlas.store.company_lists import (
    CompanyList,
    company_lists,
    company_rows,
    find_company_list,
    make_company_list,
)
from atlas.store.prospects import Made, list_rows, make_list
from atlas.tools.arguments import count, text
from atlas.tools.atlas_data_rows import listed_company, prospects_of
from atlas.tools.atlas_lookup_gate import Searched, gate, rest_needs_a_quote, search_pages
from atlas.tools.atlas_search_schema import (
    COMPANIES,
    PEOPLE,
    company_filters,
    hiring_of,
    people_filters,
    whole,
)
from atlas.tools.prospects import named_list, shown_row
from atlas.tools.registry import JsonObject, ToolContext, register, tool_error

type Asking[T] = Callable[[str | None, int], Awaitable[Page[T]]]


async def atlas_find_companies(args: JsonObject, context: ToolContext) -> str:
    passed = gate(context, "companies", doing="finding companies", things="companies")
    if isinstance(passed, str):
        return tool_error(passed)
    lookups, quote = passed
    filters, hiring = company_filters(args), hiring_of(args)
    if filters.is_empty() and hiring.is_empty():
        return tool_error(
            "Say which companies: industries, keywords, size, headquarters, funding, revenue, or"
            " the jobs they're hiring for."
        )
    if not hiring.is_empty() and filters.by_funding_or_revenue():
        return tool_error(
            "A search by who is hiring can't also filter by funding or revenue: search without"
            " one of them."
        )
    asked_for = count(args, "most", quote.room)
    searched: Searched[Company] = Searched()
    ask = _asking(lookups, filters, hiring)
    await search_pages(context, quote, ask, searched, until=min(asked_for, quote.room))
    rest_needs_a_quote(searched, quote, asked_for, "companies")
    if not searched.found:
        if searched.stopped:
            return tool_error(searched.stopped)
        return _answer(
            {"found": 0, "charged_micro_usd": searched.charged},
            "Found no companies matching, so nothing was charged. Widen the search: fewer"
            " filters, a wider place or size, or other keywords.",
        )
    criteria: dict[str, Any] = {"company": filters.body()}
    if not hiring.is_empty():
        criteria["job"] = hiring.body()
    listed = make_company_list(
        context.database,
        name=text(args, "name") or "Companies",
        ask=text(args, "ask") or "",
        search=criteria,
        companies=[listed_company(each) for each in searched.found],
        session_id=context.session_id,
        tool_call_id=context.tool_call_id,
        now=context.clock().timestamp(),
    )
    return _found_companies(listed, searched, context)


def _asking(lookups: Blitz, filters: CompanyFilters, hiring: Hiring) -> Asking[Company]:
    """A page of the company search, or of who is hiring when the search names jobs."""

    async def ask(after: str | None, most: int) -> Page[Company]:
        if hiring.is_empty():
            return await lookups.companies(filters, most=most, after=after)
        return await lookups.hiring(hiring, filters, most=most, after=after)

    return ask


def _found_companies(listed: CompanyList, searched: Searched[Company], context: ToolContext) -> str:
    said = (
        f"Found {listed.size:,} {'company' if listed.size == 1 else 'companies'},"
        f" {dollars(searched.charged)} from the Sales quote, and kept them as the company list"
        f" “{listed.name}”: find the people at them with FindProspects."
    )
    if searched.stopped:
        said += f" It stopped early: {searched.stopped}"
    rows = company_rows(context.database, listed.id, limit=config.prospects().page)
    return _answer(
        {
            "company_list_id": listed.id,
            "company_list": listed.name,
            "found": listed.size,
            "charged_micro_usd": searched.charged,
            "rows": [
                {"row": each.row, **{k: v for k, v in vars(each.company).items() if v}}
                for each in rows
            ],
        },
        said,
    )


async def atlas_find_people(args: JsonObject, context: ToolContext) -> str:
    passed = gate(context, "people", doing="finding people", things="people")
    if isinstance(passed, str):
        return tool_error(passed)
    lookups, quote = passed
    people, filters = people_filters(args), company_filters(args)
    at = _companies_at(args, context)
    if isinstance(at, str):
        return tool_error(at)
    if not at and people.is_empty() and filters.is_empty():
        return tool_error(
            "Say who to find: titles, levels, departments or places, at a company list's"
            " companies or at companies these filters match."
        )
    # One page of the employee finder a company, which pages by number at a fixed size.
    per_company = min(whole(args, "per_company") or 0, PAGE)
    if per_company and not at:
        return tool_error("per_company finds people at a company list's companies: name one.")
    asked_for = count(args, "most", quote.room)
    wanted = min(asked_for, quote.room)
    searched: Searched[Person] = Searched()
    if per_company:
        await _at_each(lookups, quote, context, people, at, searched, wanted, per_company)
    else:
        batches = [at[start : start + PAGE] for start in range(0, len(at), PAGE)] or [()]
        for batch in batches:
            ask = _across(lookups, people, filters, batch)
            await search_pages(context, quote, ask, searched, until=wanted)
    rest_needs_a_quote(searched, quote, asked_for, "people")
    if not searched.found:
        if searched.stopped:
            return tool_error(searched.stopped)
        return _answer(
            {"found": 0, "charged_micro_usd": searched.charged},
            "Found nobody matching, so nothing was charged. Widen the search: fewer filters,"
            " similar titles, or more companies.",
        )
    made = make_list(
        context.database,
        name=text(args, "name") or "People",
        ask=text(args, "ask") or "",
        source=PROVIDER,
        search={"company": filters.body(), "people": people.body(), "at": len(at)},
        people=prospects_of(searched.found),
        session_id=context.session_id,
        tool_call_id=context.tool_call_id,
        now=context.clock().timestamp(),
    )
    return _found_people(made, searched, context)


def _companies_at(args: JsonObject, context: ToolContext) -> tuple[str, ...] | str:
    """The LinkedIn pages of the companies on the list named, if one is; why not, for the
    model."""
    named = text(args, "companies")
    if named is None:
        return ()
    listed = find_company_list(context.database, named)
    if listed is None:
        names = ", ".join(f"“{each.name}”" for each in company_lists(context.database)[:20])
        return f"No company list is called {named}. " + (
            f"The user's company lists: {names}." if names else "Find companies first."
        )
    at = tuple(
        row.company.linkedin
        for row in company_rows(context.database, listed.id)
        if row.company.linkedin
    )
    return at or f"None of the companies on “{listed.name}” has a LinkedIn page to search."


def _across(
    lookups: Blitz, people: PeopleFilters, filters: CompanyFilters, at: tuple[str, ...]
) -> Asking[Person]:
    """A page of people across the companies `at` (or those `filters` match)."""

    async def ask(after: str | None, most: int) -> Page[Person]:
        return await lookups.people(people, at=at, filters=filters, most=most, after=after)

    return ask


async def _at_each(
    lookups: Blitz,
    quote: Covering,
    context: ToolContext,
    people: PeopleFilters,
    at: tuple[str, ...],
    searched: Searched[Person],
    wanted: int,
    per_company: int,
) -> None:
    """At most `per_company` people at each company in turn: the employee finder by level,
    department and country, or a people search at that one company when titles or cities
    narrow it, which the employee finder doesn't take."""
    by_title = bool(people.titles or people.exclude_titles or people.cities)
    for company in at:
        if searched.stopped or len(searched.found) >= wanted:
            return
        until = min(wanted, len(searched.found) + per_company)
        if by_title:
            ask = _across(lookups, people, CompanyFilters(), (company,))
        else:
            ask = _employees(lookups, company, people)
        await search_pages(context, quote, ask, searched, until=until)


def _employees(lookups: Blitz, company: str, people: PeopleFilters) -> Asking[Person]:
    async def ask(after: str | None, most: int) -> Page[Person]:
        return await lookups.employees(company, people, most=most, page=int(after or 1))

    return ask


def _found_people(made: Made, searched: Searched[Person], context: ToolContext) -> str:
    listed = made.list
    said = (
        f"Found {len(searched.found):,} {'person' if len(searched.found) == 1 else 'people'},"
        f" {dollars(searched.charged)} from the Sales quote, and kept"
    )
    said += (
        f" them as the list “{listed.name}”."
        if listed.size == len(searched.found)
        else f" {listed.size:,} as the list “{listed.name}”."
    )
    if made.left_out:
        one = made.left_out == 1
        who, kept = ("is someone", "wasn't") if one else ("are people", "weren't")
        said += f" {made.left_out:,} of them {who} the user left out, so {kept} kept."
    said += " Find their work emails with FindProspectEmails."
    if searched.stopped:
        said += f" It stopped early: {searched.stopped}"
    page = list_rows(context.database, listed.id, limit=config.prospects().page)
    return _answer(
        {
            **named_list(listed),
            "found": len(searched.found),
            "left_out": made.left_out,
            "charged_micro_usd": searched.charged,
            "rows": [shown_row(row) for row in page.rows],
        },
        said,
    )


def _answer(result: dict[str, Any], message: str) -> str:
    return json.dumps({**result, "message": message}, ensure_ascii=False)


register(
    "FindProspectCompanies",
    COMPANIES,
    atlas_find_companies,
    check_fn=lookups_configured,
    spends_credits=True,
    namespace="atlas",
    step=("find", "companies"),
    status="prospecting",
    from_others=True,
)
register(
    "FindProspects",
    PEOPLE,
    atlas_find_people,
    check_fn=lookups_configured,
    spends_credits=True,
    namespace="atlas",
    step=("find", "people at them"),
    status="prospecting",
    from_others=True,
)
