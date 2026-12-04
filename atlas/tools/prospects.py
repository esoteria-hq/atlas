"""Prospect lists from chat: `FindApolloProspects` keeps people found in Apollo (free) as a named
list, `ReadProspectList` reads a list a page at a time (kept, has an email, fits by its research
answer) or names the user's lists, `EditProspectList` drops or keeps rows by number, name or rule
(Atlas's own record, so no card); someone the user left out is never kept. A list is the unit
every later step takes, by its id or name, so hundreds of people never pass through the model:
tools answer with a count, a page of rows and the list's id."""

import json
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

import httpx

from atlas import config
from atlas.connections.apollo_people import PeopleSearch, find_people
from atlas.connections.reach import NotConnected
from atlas.integrations.errors import ProviderError
from atlas.integrations.json_shapes import json_list
from atlas.store.prospects import (
    Choice,
    ProspectList,
    ProspectRow,
    choose,
    find_list,
    list_rows,
    make_list,
    prospect_lists,
)
from atlas.tools.arguments import addresses, count, text
from atlas.tools.connected import reach_from
from atlas.tools.registry import Account, Effects, JsonObject, ToolContext, register, tool_error

# Apollo's seniorities, as its people search names them.
SENIORITIES = (
    "owner",
    "founder",
    "c_suite",
    "partner",
    "vp",
    "head",
    "director",
    "manager",
    "senior",
    "entry",
    "intern",
)
_FREE = "free: no credits spent"


async def prospects_find(args: JsonObject, context: ToolContext) -> str:
    search = _search(args)
    if search.is_empty():
        return tool_error(
            "Say who to find: titles, seniorities, places, company size, company domains or"
            " keywords."
        )
    settings = config.prospects()
    wanted = count(args, "count", settings.max_per_list, at_most=settings.max_per_list)
    try:
        reach = reach_from(context, text(args, "account"), "apollo")
        found = await find_people(reach, search, wanted=wanted)
    except (NotConnected, ProviderError) as error:
        return tool_error(str(error))
    except httpx.HTTPError:
        return tool_error("Apollo didn't answer. Try again in a minute.")
    if not found.people:
        return _answer(
            {"found": 0, "in_apollo": found.total},
            f"Apollo found nobody matching ({_FREE}). Widen the search: fewer filters, a wider"
            " place or company size, or similar titles.",
        )
    made = make_list(
        context.database,
        name=text(args, "name") or _named(search),
        ask=text(args, "ask") or "",
        source="apollo",
        search=search.filters(),
        people=found.people,
        session_id=context.session_id,
        tool_call_id=context.tool_call_id,
        now=context.clock().timestamp(),
    )
    listed = made.list
    page = list_rows(context.database, listed.id, limit=settings.page)
    said = f"Found {len(found.people):,} people in Apollo ({_FREE})"
    if made.left_out:
        said += (
            f" and kept {listed.size:,} as the list “{listed.name}”: {made.left_out:,} of them"
            f" {'is someone' if made.left_out == 1 else 'are people'} the user left out."
        )
    else:
        said += f" and kept them as the list “{listed.name}”."
    if found.total > len(found.people):
        said += (
            f" Apollo has {found.total:,} matching; the list holds the first"
            f" {len(found.people):,} (a list holds at most {settings.max_per_list:,})."
        )
    if page.total > len(page.rows):
        said += f" Showing rows 1–{len(page.rows)}; read on with ReadProspectList."
    return _answer(
        {
            **named_list(listed),
            "found": listed.size,
            "in_apollo": found.total,
            "left_out": made.left_out,
            "rows": [shown_row(row) for row in page.rows],
        },
        said,
    )


def prospect_list(args: JsonObject, context: ToolContext) -> str:
    named = text(args, "list")
    if named is None:
        return _lists(context)
    listed = find_list(context.database, named)
    if listed is None:
        return tool_error(no_list_named(context, named))
    shown = text(args, "rows") or "kept"
    kept = {"kept": True, "dropped": False}.get(shown)
    has_email = args.get("has_email")
    with_email = has_email if isinstance(has_email, bool) else None
    fits = tuple(addresses(args, "answer_is"))
    size = config.prospects().page
    wanted = count(args, "page", 1)
    page = list_rows(
        context.database,
        listed.id,
        kept=kept,
        has_email=with_email,
        answer_is=fits,
        offset=(wanted - 1) * size,
        limit=size,
    )
    pages = max(1, -(-page.total // size))
    which = {"kept": f"the {page.total:,} kept", "dropped": f"the {page.total:,} dropped"}.get(
        shown, f"all {page.total:,} rows"
    )
    if with_email is not None:
        which += " with an email" if with_email else " without an email"
    if fits:
        which += f" whose research answer is {' or '.join(fits)}"
    if not page.rows:
        said = f"No rows on page {wanted} of {which} on “{listed.name}”."
    else:
        first = (wanted - 1) * size + 1
        said = f"Rows {first}–{first + len(page.rows) - 1} of {which} on “{listed.name}”."
    return _answer(
        {
            **named_list(listed),
            "ask": listed.ask,
            "size": listed.size,
            "kept": listed.kept,
            "source": shown_source(listed.source),
            "page": wanted,
            "pages": pages,
            "rows": [shown_row(row) for row in page.rows],
        },
        said,
    )


_WHICH_ROWS = (
    "Say which rows: by number (rows), by name (names) or by a rule (title_has, company_has,"
    " place_has, has_email, answer_is)."
)


def prospects_keep(args: JsonObject, context: ToolContext) -> str:
    named = text(args, "list")
    if named is None:
        return tool_error("Say which list: its id or name.")
    listed = find_list(context.database, named)
    if listed is None:
        return tool_error(no_list_named(context, named))
    action = text(args, "action")
    if action not in ("drop", "keep", "keep_only"):
        return tool_error("action is drop, keep or keep_only.")
    has_email = args.get("has_email")
    choice = Choice(
        rows=tuple(_numbers(args, "rows")),
        names=tuple(addresses(args, "names")),
        title_has=tuple(addresses(args, "title_has")),
        company_has=tuple(addresses(args, "company_has")),
        place_has=tuple(addresses(args, "place_has")),
        has_email=has_email if isinstance(has_email, bool) else None,
        answer_is=tuple(addresses(args, "answer_is")),
    )
    if choice.is_empty():
        return tool_error(_WHICH_ROWS)
    chosen = choose(context.database, listed.id, choice, action)
    now = find_list(context.database, listed.id) or listed
    tally = f"{now.kept:,} of {now.size:,} kept on “{now.name}”."
    kept = chosen.matched - chosen.left_out
    if not chosen.matched:
        said = f"No rows matched, so nothing changed: {tally}"
    elif action == "drop":
        said = f"Dropped {_rows(chosen.matched)}: {tally}"
    else:
        said = f"Kept {'only ' if action == 'keep_only' else ''}{_rows(kept)}: {tally}"
    if chosen.left_out:
        who = "is someone" if chosen.left_out == 1 else "are people"
        said += f" {chosen.left_out:,} {who} the user left out, so stayed dropped."
    return _answer(
        {
            **named_list(now),
            "matched": chosen.matched,
            "changed": chosen.changed,
            "left_out": chosen.left_out,
            "size": now.size,
            "kept": now.kept,
        },
        said,
    )


def _rows(n: int) -> str:
    return f"{n:,} row" if n == 1 else f"{n:,} rows"


def _numbers(args: JsonObject, name: str) -> list[int]:
    given = json_list(args.get(name))
    return [n for n in given if isinstance(n, int) and not isinstance(n, bool) and n > 0]


def _lists(context: ToolContext) -> str:
    lists = prospect_lists(context.database)
    zone = config.rep_timezone() or UTC
    return _answer(
        {
            "lists": [
                {
                    **named_list(listed),
                    "size": listed.size,
                    "kept": listed.kept,
                    "made": datetime.fromtimestamp(listed.created_at, zone).date().isoformat(),
                }
                for listed in lists
            ]
        },
        f"The user has {len(lists)} prospect lists."
        if lists
        else "The user has no prospect lists yet: find people with FindApolloProspects.",
    )


def no_list_named(context: ToolContext, named: str) -> str:
    """For the model: no list is called `named`, and the rep's lists (the newest 20)."""
    names = ", ".join(f"“{listed.name}”" for listed in prospect_lists(context.database)[:20])
    return f"No prospect list is called {named}. " + (
        f"The user's lists: {names}." if names else "The user has none yet."
    )


def _search(args: JsonObject) -> PeopleSearch:
    return PeopleSearch(
        titles=tuple(addresses(args, "titles")),
        similar_titles=args.get("similar_titles") is not False,
        seniorities=tuple(s for s in addresses(args, "seniorities") if s in SENIORITIES),
        person_locations=tuple(addresses(args, "person_locations")),
        company_locations=tuple(addresses(args, "company_locations")),
        employees_min=_whole(args, "employees_min"),
        employees_max=_whole(args, "employees_max"),
        company_domains=tuple(addresses(args, "company_domains")),
        keywords=text(args, "keywords") or "",
    )


def _named(search: PeopleSearch) -> str:
    """A name for a list the model didn't name, from what it searched for."""
    who = ", ".join(search.titles[:2]) or search.keywords or "People"
    where = ", ".join((*search.person_locations, *search.company_locations)[:2])
    return f"{who} in {where}" if where else who


def _whole(args: JsonObject, name: str) -> int | None:
    value = args.get(name)
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def named_list(listed: ProspectList) -> dict[str, Any]:
    return {"list_id": listed.id, "list": listed.name}


# Atlas's own lookups' lists, by the word the model reads: Atlas's suppliers are never named.
_SOURCES = {"blitz": "atlas"}


def shown_source(source: str) -> str:
    """Where a list's people came from, as the model reads it: an app's name, or "atlas" for
    Atlas's own lookups."""
    return _SOURCES.get(source, source)


def shown_row(row: ProspectRow) -> dict[str, Any]:
    """A row as the model reads it: its number, the person's fields that are known, its research
    answer (the question, answer, why and source) once it has one, and `kept: false` when
    dropped."""
    person = row.prospect
    fields = {
        "name": person.name,
        "title": person.title,
        "company": person.company,
        "website": person.website,
        "place": person.place,
        "linkedin": person.linkedin,
        "email": person.email,
        "email_status": person.email_status,
        "phone": person.phone,
        "phone_status": person.phone_status,
        "provider_record_id": person.provider_record_id,
    }
    shown: dict[str, Any] = {"row": row.row, **{k: v for k, v in fields.items() if v}}
    if row.research is not None:
        shown["research"] = asdict(row.research)
    if not row.kept:
        shown["kept"] = False
    return shown


def _answer(result: dict[str, Any], message: str) -> str:
    return json.dumps({**result, "message": message}, ensure_ascii=False)


_FIND: JsonObject = {
    "description": (
        "Find people in the user's Apollo by title, seniority, place, company size, company"
        " domain and keywords, and keep them as a named prospect list. Free: Apollo's people"
        " search spends no credits and gives no emails (FindApolloEmails gets those). Turn the"
        " user's words into these filters (an industry goes in keywords). Not for Atlas's own"
        " paid finders on a Sales quote (FindProspects). To narrow or widen, find again into a"
        " new list. Returns the list's id and name, how many were kept, how many Apollo has and"
        " the first rows; later steps take the list by its id or name, never the people"
        " themselves."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "name": {
                "type": "string",
                "description": "Required. A short name for the list, the way the user would say"
                " it.",
            },
            "ask": {"type": "string", "description": "Optional. The user's ask, in their words."},
            "titles": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Optional. Job titles to find (Head of Sales).",
            },
            "similar_titles": {
                "type": "boolean",
                "description": "Optional. Also titles like these; default true.",
            },
            "seniorities": {
                "type": "array",
                "items": {"type": "string", "enum": SENIORITIES},
                "description": "Optional. Seniorities to keep.",
            },
            "person_locations": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Optional. Where the people are: a city, state or country.",
            },
            "company_locations": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Optional. Where their companies are based.",
            },
            "employees_min": {
                "type": "integer",
                "description": "Optional. The fewest employees their company has.",
            },
            "employees_max": {
                "type": "integer",
                "description": "Optional. The most employees their company has.",
            },
            "company_domains": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Optional. Only people at these companies' website domains"
                " (acme.com).",
            },
            "keywords": {
                "type": "string",
                "description": "Optional. Words about the people or their companies, such as an"
                " industry.",
            },
            "count": {
                "type": "integer",
                "description": "Optional. How many people at most; default and most a list holds.",
            },
            "account": {
                "type": "string",
                "description": "Optional. The Apollo account, when the user connected several.",
            },
        },
        "required": ["name"],
    },
}

_LIST: JsonObject = {
    "description": (
        "Read a prospect list a page at a time: its kept rows by default, or the dropped ones,"
        " or all; only rows with (or without) an email; only rows that fit, by their research"
        " answer (answer_is yes). Without a list, names the user's lists, newest first, with"
        " their ids. Not for changing a list (EditProspectList). Returns the page's rows (row"
        " number, name, title, company, place, links, email and phone with their status, research"
        " answer), the page and how many pages; or the user's lists with their sizes."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "list": {
                "type": "string",
                "description": "Optional. The list's id or name; left out, names the user's lists.",
            },
            "page": {"type": "integer", "description": "Optional. From 1; default 1."},
            "rows": {
                "type": "string",
                "enum": ["kept", "dropped", "all"],
                "description": "Optional. kept (the default), dropped or all rows.",
            },
            "has_email": {
                "type": "boolean",
                "description": "Optional. true for only rows with an email, false for only rows"
                " without one.",
            },
            "answer_is": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Optional. Only rows whose research answer is one of these, such"
                " as yes.",
            },
        },
    },
}


def _words(what: str) -> JsonObject:
    return {
        "type": "array",
        "items": {"type": "string"},
        "description": f"Optional. Rows whose {what} has any of these words.",
    }


_KEEP: JsonObject = {
    "description": (
        "Drop rows from a prospect list or keep them: by row number, by name, or by a rule"
        " (words in the title, company or place, any of them matching; whether a row has an"
        " email; its research answer, such as answer_is yes). Given several, a row must be"
        " among the numbers or names and match every rule."
        " keep_only keeps the rows chosen and drops the rest. Changes only Atlas's own list, at"
        " once; someone the user left out is never kept. Not for reading a list"
        " (ReadProspectList) or finding more people (FindApolloProspects). Returns how many rows"
        " matched and changed, who was left out, and the list's size and kept rows now."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "list": {"type": "string", "description": "Required. The list's id or name."},
            "action": {
                "type": "string",
                "enum": ["drop", "keep", "keep_only"],
                "description": "Required. drop the rows chosen, keep them (back), or keep_only"
                " them and drop the rest.",
            },
            "rows": {
                "type": "array",
                "items": {"type": "integer"},
                "description": "Optional. Row numbers, as ReadProspectList shows them.",
            },
            "names": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Optional. People's names.",
            },
            "title_has": _words("title"),
            "company_has": _words("company"),
            "place_has": _words("place"),
            "has_email": {
                "type": "boolean",
                "description": "Optional. true for rows with an email, false for rows without one.",
            },
            "answer_is": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Optional. Rows whose research answer is one of these, such as yes.",
            },
        },
        "required": ["list", "action"],
    },
}

register(
    "FindApolloProspects",
    _FIND,
    prospects_find,
    needs=Account("apollo"),
    namespace="atlas",
    step=("find", "prospects"),
    status="prospecting",
    effects=Effects(scope_checked=True),
    row=("Find people", "spends"),
    from_others=True,
)
register(
    "ReadProspectList",
    _LIST,
    prospect_list,
    namespace="atlas",
    step=("read", "a prospect list"),
    status="reading",
    from_others=True,
)
register(
    "EditProspectList",
    _KEEP,
    prospects_keep,
    namespace="atlas",
    step=("keep", "prospects on a list"),
    effects=Effects(acts=True, made_or_sent=True),
)
