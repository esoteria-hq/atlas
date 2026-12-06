"""`FindProspectEmails` and `FindProspectPhones` (chat and its Subagents): Atlas finds people's work
emails, and US people's phones, itself, from their LinkedIn profiles, on Esoteria's Blitz key
(`integrations.blitz`), inside an accepted Sales quote (`atlas_lookup_gate`), never looking up
more than the quote's line allows: those past it are counted, for a new quote. Emails go on a
prospect list (a new one from the people given, its source Blitz, or a list the rep has); phones
on a list the rep has, for its people in the US only. Anyone the rep left out is dropped first,
each find is written onto its row as it comes back, charged the records Blitz counted, and a
miss is free. Atlas's supplier is never named to the rep."""

import json
import sqlite3
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace

from atlas import config
from atlas.approvals.sales_quotes import Covering, dollars
from atlas.integrations.blitz import PROVIDER, Blitz, Found, lookups_configured
from atlas.integrations.json_shapes import json_objects
from atlas.store.atlas_balance import NotCovered
from atlas.store.left_out import left_out_people
from atlas.store.prospects import (
    Prospect,
    ProspectList,
    ProspectRow,
    drop_left_out,
    find_list,
    is_left_out,
    list_rows,
    make_list,
    rows_without_email,
    rows_without_phone,
    write_emails,
    write_phones,
)
from atlas.tools.arguments import text
from atlas.tools.atlas_lookup_gate import PAST_THE_QUOTE, LookupNotAsked, asked, charged, gate
from atlas.tools.prospects import named_list, no_list_named, shown_row
from atlas.tools.registry import JsonObject, ToolContext, register, tool_error

# A row's email_status or phone_status for what Atlas's own lookups found: Blitz says no more.
FOUND_BY_ATLAS = "from_atlas_data_partner"
# How the places Atlas's lookups and the rep's apps give end when the person is in the US.
_THE_US = frozenset({"us", "usa", "united states", "united states of america"})


@dataclass(frozen=True)
class _Finding:
    """One kind of lookup: what it finds (one, many), how Blitz is asked, and how a find or a
    miss is written onto its row."""

    one: str
    many: str
    ask: Callable[[Blitz, str], Awaitable[Found]]
    write: Callable[[sqlite3.Connection, str, ProspectRow, Found], None]


def _write_email(
    database: sqlite3.Connection, list_id: str, row: ProspectRow, found: Found
) -> None:
    status = FOUND_BY_ATLAS if found.value else "not_found"
    write_emails(
        database,
        list_id,
        [(row.row, replace(row.prospect, email=found.value, email_status=status))],
    )


def _write_phone(
    database: sqlite3.Connection, list_id: str, row: ProspectRow, found: Found
) -> None:
    status = FOUND_BY_ATLAS if found.value else "not_found"
    write_phones(database, list_id, [(row.row, found.value, status)])


_EMAILS = _Finding("work email", "work emails", Blitz.work_email, _write_email)
_PHONES = _Finding("phone", "phones", Blitz.phone, _write_phone)


async def atlas_find_emails(args: JsonObject, context: ToolContext) -> str:
    passed = gate(context, "work_emails", doing="finding work emails", things="lookups")
    if isinstance(passed, str):
        return tool_error(passed)
    lookups, quote = passed
    chosen = _people(args, context)
    if isinstance(chosen, str):
        return tool_error(chosen)
    listed, left_out = chosen
    rows = rows_without_email(context.database, listed.id)
    linked = [row for row in rows if row.prospect.linkedin]
    if rows and not linked:
        return tool_error(
            f"None of the {len(rows):,} people has a LinkedIn profile, which the lookup needs."
        )
    tally = _Tally(left_out=left_out, without_linkedin=len(rows) - len(linked))
    await _look_up_each(_EMAILS, lookups, quote, listed, linked, context, tally)
    return _answer(_EMAILS, listed, tally, context)


async def atlas_find_phones(args: JsonObject, context: ToolContext) -> str:
    passed = gate(context, "phones", doing="finding phones", things="lookups")
    if isinstance(passed, str):
        return tool_error(passed)
    lookups, quote = passed
    named = text(args, "list")
    if named is None:
        return tool_error("Say whose phones to find: a prospect list's id or name.")
    listed = find_list(context.database, named)
    if listed is None:
        return tool_error(no_list_named(context, named))
    left_out = len(drop_left_out(context.database, listed.id))
    rows = rows_without_phone(context.database, listed.id)
    linked = [row for row in rows if row.prospect.linkedin]
    here = [row for row in linked if _in_the_us(row.prospect.place)]
    if linked and not here:
        return tool_error(
            f"None of the {len(linked):,} people is in the US, and Atlas finds US phones only."
        )
    tally = _Tally(left_out=left_out, without_linkedin=len(rows) - len(linked))
    tally.outside_the_us = len(linked) - len(here)
    await _look_up_each(_PHONES, lookups, quote, listed, here, context, tally)
    return _answer(_PHONES, listed, tally, context)


def _in_the_us(place: str) -> bool:
    """Whether the person's place ("Austin, TX, US", "United States") ends in the US."""
    return place.rpartition(",")[2].strip().casefold() in _THE_US


class _Tally:
    """What one call did: looked up, found, charged; those dropped as left out, those without a
    LinkedIn profile, those outside the US (for phones), those past the quote, and why it stopped
    early."""

    def __init__(self, *, left_out: int, without_linkedin: int) -> None:
        self.looked_up = self.found = self.charged = 0
        self.left_out, self.without_linkedin = left_out, without_linkedin
        self.outside_the_us = self.beyond = 0
        self.stopped: str | None = None


async def _look_up_each(
    finding: _Finding,
    lookups: Blitz,
    quote: Covering,
    listed: ProspectList,
    rows: list[ProspectRow],
    context: ToolContext,
    tally: _Tally,
) -> None:
    """Look up each row in turn, as far as the quote's line has room: each charged and written
    onto the list as it comes back, until Blitz refuses, the rep presses Stop or the quote is
    used (the rows left counted as past it)."""
    for index, row in enumerate(rows):
        try:
            passed = await asked(context, quote, 1, _asking(finding, lookups, listed, row, context))
        except _LeftOut:
            tally.left_out += 1
            continue
        if isinstance(passed, str):
            if passed == PAST_THE_QUOTE:
                tally.beyond = len(rows) - index
            else:
                tally.stopped = passed
            return
        claim, found = passed
        try:
            tally.charged += charged(
                context,
                claim,
                found=int(bool(found.value)),
                records=found.records,
                reference=found.request_id,
            )
        except NotCovered:
            tally.beyond = len(rows) - index
            return
        finding.write(context.database, listed.id, row, found)
        tally.looked_up += 1
        tally.found += bool(found.value)


class _LeftOut(LookupNotAsked):
    """The person was excluded after the tool read its rows, before provider dispatch."""


def _asking(
    finding: _Finding, lookups: Blitz, listed: ProspectList, row: ProspectRow, context: ToolContext
) -> Callable[[int], Awaitable[Found]]:
    async def ask(_: int) -> Found:
        if is_left_out(row.prospect, left_out_people(context.database)):
            drop_left_out(context.database, listed.id)
            raise _LeftOut()
        return await finding.ask(lookups, row.prospect.linkedin)

    return ask


def _people(args: JsonObject, context: ToolContext) -> tuple[ProspectList, int] | str:
    """The list to look up, and how many on it the rep left out (dropped first): a new list of
    the people given, or the rep's list named."""
    named = text(args, "list")
    if named is not None:
        listed = find_list(context.database, named)
        if listed is None:
            return no_list_named(context, named)
        return listed, len(drop_left_out(context.database, listed.id))
    people = [_person(given) for given in _given(args)]
    if not people:
        return "Say whose emails to find: people, each with a name and LinkedIn profile, or a list."
    if len(people) > config.prospects().max_per_list:
        return f"A list holds at most {config.prospects().max_per_list:,} people."
    made = make_list(
        context.database,
        name=text(args, "name") or "Work emails",
        ask=text(args, "ask") or "",
        source=PROVIDER,
        search={},
        people=people,
        session_id=context.session_id,
        tool_call_id=context.tool_call_id,
        now=context.clock().timestamp(),
    )
    return made.list, made.left_out


def _given(args: JsonObject) -> list[JsonObject]:
    return json_objects(args.get("people"))


def _person(given: JsonObject) -> Prospect:
    def field(name: str) -> str:
        value = given.get(name)
        return value.strip() if isinstance(value, str) else ""

    return Prospect(
        name=field("name"),
        title=field("title"),
        company=field("company"),
        linkedin=field("linkedin"),
    )


def _answer(finding: _Finding, listed: ProspectList, tally: _Tally, context: ToolContext) -> str:
    missed = tally.looked_up - tally.found
    founds = f"1 {finding.one}" if tally.found == 1 else f"{tally.found:,} {finding.many}"
    said = (
        f"Looked up {tally.looked_up:,} {'person' if tally.looked_up == 1 else 'people'}: found"
        f" {founds}, {dollars(tally.charged)} from the Sales quote; {missed:,} not found, free."
        f" They're on the list “{listed.name}”."
    )
    if tally.left_out:
        said += f" {tally.left_out:,} the user left out {'was' if tally.left_out == 1 else 'were'}"
        said += " dropped first."
    if tally.without_linkedin:
        said += f" {tally.without_linkedin:,} had no LinkedIn profile, so weren't looked up."
    if tally.outside_the_us:
        isnt = "isn't" if tally.outside_the_us == 1 else "aren't"
        said += f" {tally.outside_the_us:,} {isnt} in the US, where Atlas finds phones, so"
        said += f" {'wasn' if tally.outside_the_us == 1 else 'weren'}'t looked up."
    if tally.beyond:
        are = "is" if tally.beyond == 1 else "are"
        said += f" {tally.beyond:,} more {are} past what the quote covers: propose a new quote"
        said += " for the rest."
    if tally.stopped:
        said += f" It stopped early: {tally.stopped}"
    page = list_rows(context.database, listed.id, limit=config.prospects().page)
    result = {
        **named_list(listed),
        "looked_up": tally.looked_up,
        "found": tally.found,
        "not_found": missed,
        "charged_micro_usd": tally.charged,
        "left_out": tally.left_out,
        **({"outside_the_us": tally.outside_the_us} if finding is _PHONES else {}),
        "rows": [shown_row(row) for row in page.rows],
        "message": said,
    }
    return json.dumps(result, ensure_ascii=False)


_EMAILS_SCHEMA: JsonObject = {
    "description": (
        "Find people's work emails with Atlas's own lookups, from their LinkedIn profiles,"
        " inside the Sales quote the user paid for in this task; refused without one. Give the"
        " people (each with a name and LinkedIn profile) to put them on a new prospect list, or"
        " name a list. Each email found is charged against the quote; one not found is free."
        " Not for emails from the user's own Apollo (FindApolloEmails). Returns how many were"
        " found and the list's first rows."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "people": {
                "type": "array",
                "description": "The people to find emails for, instead of a list; give"
                " people or list.",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "linkedin": {"type": "string", "description": "Their profile's address."},
                        "title": {"type": "string"},
                        "company": {"type": "string"},
                    },
                    "required": ["name", "linkedin"],
                },
            },
            "name": {
                "type": "string",
                "description": "Optional. A short name for the new list of people.",
            },
            "ask": {"type": "string", "description": "Optional. The user's ask, in their words."},
            "list": {
                "type": "string",
                "description": "A list's id or name, instead of people; give people or list.",
            },
        },
    },
}

_PHONES_SCHEMA: JsonObject = {
    "description": (
        "Find phones for the people on a prospect list who are in the US, with Atlas's own"
        " lookups, from their LinkedIn profiles, inside the Sales quote the user paid for in this"
        " task; refused without one. Only when the user asks for phones. Each phone found is"
        " charged against the quote; one not found is free. Not for emails (FindProspectEmails)."
        " Returns how many were found and the list's first rows."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "list": {"type": "string", "description": "Required. The list's id or name."}
        },
        "required": ["list"],
    },
}

register(
    "FindProspectEmails",
    _EMAILS_SCHEMA,
    atlas_find_emails,
    check_fn=lookups_configured,
    spends_credits=True,
    namespace="atlas",
    step=("find", "work emails"),
    status="prospecting",
    from_others=True,
)
register(
    "FindProspectPhones",
    _PHONES_SCHEMA,
    atlas_find_phones,
    check_fn=lookups_configured,
    spends_credits=True,
    namespace="atlas",
    step=("find", "phone numbers"),
    status="prospecting",
    from_others=True,
)
