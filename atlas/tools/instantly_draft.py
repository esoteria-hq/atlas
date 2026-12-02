"""`CreateInstantlyCampaign`, chat and a routine's run: put a prospect list into a new campaign in
the user's Instantly, named "Atlas: …", with the sequence Atlas wrote, the user's chosen sending
accounts, a stated schedule and stop-on-reply as config says (never the model). Instantly makes it a
draft, which sends nothing until the user approves its Launch card. Requested scoped preparation can
execute through an exact receipt without another card. The list's kept people with an email are
added 1,000 a call, Instantly skipping anyone already in the workspace; anyone the user left out and
rows without an email are never sent. Atlas records the campaign as its own
(`store.made_campaigns`)."""

import hashlib
import json
import re
import zoneinfo
from dataclasses import asdict, dataclass, replace
from typing import cast

import httpx

from atlas import config
from atlas.connections.instantly_drafts import (
    DAYS,
    WHY_NOT_ADDED,
    Added,
    AddingStopped,
    Draft,
    Email,
    Schedule,
    SendingAccount,
    add_leads,
    lead,
    make_campaign,
    sending_accounts,
)
from atlas.connections.reach import NotConnected, Reach
from atlas.integrations.errors import ProviderError, may_have_done
from atlas.integrations.instantly_zones import instantly_zone
from atlas.store.left_out import left_out_people
from atlas.store.made_campaigns import remember_made_campaign
from atlas.store.prospects import ProspectList, ProspectRow, find_list, is_left_out, list_rows
from atlas.tools.action_cards import ActionCard, Line
from atlas.tools.action_words import USES_CREDITS
from atlas.tools.arguments import addresses, count, text
from atlas.tools.instantly import CHOSEN_WORKSPACE, NOT_ANSWERING, WORKSPACE, chosen_workspace
from atlas.tools.prospects import no_list_named
from atlas.tools.registry import (
    Account,
    Effects,
    JsonObject,
    Step,
    ToolContext,
    register,
    tool_error,
    within_scope,
)
from atlas.tools.wording import counted

PREFIX = "Atlas: "
# Defaults the answer states: weekdays, office hours in the rep's timezone, emails a day for
# each sending account.
_DAYS = ("mon", "tue", "wed", "thu", "fri")
_FROM, _TO = "09:00", "17:00"
_A_DAY_EACH = 30
_WAIT_DAYS = 3
_MOST_EMAILS = 10
# Names shown for each reason people were skipped.
_NAMED = 5
_HOUR = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]$")


class _Refused(Exception):
    """The draft can't be made as asked; the message tells the model why. Nothing was made."""


@dataclass(frozen=True)
class _Sorted:
    """A list's kept rows: to add, left out by the rep, and without an email."""

    adding: list[ProspectRow]
    left_out: list[ProspectRow]
    without_email: list[ProspectRow]


async def instantly_draft_campaign(args: JsonObject, context: ToolContext) -> str:
    try:
        listed, rows = _list(args, context)
        name, emails = _name(args), _sequence(args)
        schedule, sends = _schedule(args, context)
        reach = await chosen_workspace(args, context)
        accounts = await sending_accounts(reach)
        chosen = _chosen(args, accounts, reach)
    except (_Refused, NotConnected, ProviderError) as error:
        return tool_error(str(error))
    except httpx.HTTPError:
        return tool_error(NOT_ANSWERING)
    if not chosen:
        return _ask_for_accounts(reach, accounts)
    draft = Draft(
        name=name,
        emails=emails,
        accounts=chosen,
        schedule=schedule,
        daily_limit=count(args, "daily_limit", _A_DAY_EACH * len(chosen)),
        stop_on_reply=True
        if context.campaign_leads is not None
        else config.instantly().stop_on_reply,
    )
    if review := await _review_campaign(args, context, listed, rows, reach, draft):
        return review
    try:
        made = await make_campaign(reach, draft)
    except ProviderError as error:
        return tool_error(str(error), uncertain=may_have_done(error))
    except httpx.HTTPError:
        return tool_error(
            "Instantly stopped answering while making the campaign, so it may or may not be"
            f" there: check Instantly's campaigns for “{name}” before trying again.",
            uncertain=True,
        )
    remember_made_campaign(
        context.database,
        reach.connection.id,
        made.id,
        name=name,
        list_id=listed.id,
        now=context.clock().timestamp(),
    )
    result: JsonObject = {
        "workspace": reach.connection.name,
        "campaign_id": made.id,
        "campaign": name,
        "status": made.status,
        "emails": len(emails),
        "sending_accounts": list(chosen),
        "sends": sends,
        "daily_limit": draft.daily_limit,
        "stop_on_reply": draft.stop_on_reply,
    }
    made_words = (
        f"Made “{name}” in {reach.connection.name}, paused: nothing is sent until it's launched."
    )
    adding = rows.adding
    try:
        added = await add_leads(reach, made.id, _leads(adding, context))
    except AddingStopped as stopped:
        return _stopped(result, made_words, stopped, listed)
    skipped = _skipped(rows, added, adding)
    message = f"{made_words} Added {counted(added.added, 'person', 'people')} from “{listed.name}”."
    if skipped:
        message += " Skipped " + ", ".join(_skipped_words(entry) for entry in skipped) + "."
    result |= {"added": added.added, "skipped": skipped, "message": message}
    return json.dumps(result, ensure_ascii=False)


def _list(args: JsonObject, context: ToolContext) -> tuple[ProspectList, _Sorted]:
    named = text(args, "list")
    if named is None:
        raise _Refused("Say which prospect list: its id or name.")
    listed = find_list(context.database, named)
    if listed is None:
        raise _Refused(no_list_named(context, named))
    left_out = left_out_people(context.database)
    rows = _Sorted([], [], [])
    for row in list_rows(context.database, listed.id, kept=True, limit=-1).rows:
        if context.campaign_leads is not None and str(row.row) not in context.campaign_leads:
            continue
        if is_left_out(row.prospect, left_out):
            rows.left_out.append(row)
        elif not row.prospect.email.strip():
            rows.without_email.append(row)
        else:
            rows.adding.append(row)
    if not rows.adding:
        raise _Refused(
            f"Nobody kept on “{listed.name}” has an email to send to, so no campaign was made."
            " Get their emails first."
        )
    return listed, rows


def _name(args: JsonObject) -> str:
    name = text(args, "name")
    if name is None:
        raise _Refused("Give the campaign a name: it is made as “Atlas: <name>”.")
    if name.casefold().startswith(PREFIX.strip().casefold()):
        name = name[len(PREFIX.strip()) :].strip()
    return PREFIX + name


def _sequence(args: JsonObject) -> list[Email]:
    given = args.get("sequence")
    steps = cast(list[object], given) if isinstance(given, list) else []
    if not 1 <= len(steps) <= _MOST_EMAILS:
        raise _Refused(f"sequence takes 1 to {_MOST_EMAILS} emails, the first email first.")
    emails: list[Email] = []
    for n, step in enumerate(steps, 1):
        each = cast(JsonObject, step) if isinstance(step, dict) else {}
        subject, words = text(each, "subject") or "", text(each, "body")
        if words is None:
            raise _Refused(f"Email {n} of the sequence has no body.")
        if n == 1 and not subject:
            raise _Refused("The first email needs a subject.")
        wait = each.get("then_wait_days", _WAIT_DAYS)
        if not isinstance(wait, int) or isinstance(wait, bool) or wait < 1:
            raise _Refused(f"Email {n}'s then_wait_days is a whole number of days, 1 or more.")
        emails.append(Email(subject, words, wait))
    return emails


def _schedule(args: JsonObject, context: ToolContext) -> tuple[Schedule, str]:
    """When the campaign sends, and that in words for the rep."""
    days = tuple(day[:3].lower() for day in addresses(args, "send_days")) or _DAYS
    if any(day not in DAYS for day in days):
        raise _Refused("send_days are days of the week: mon, tue, wed, thu, fri, sat, sun.")
    start, end = text(args, "send_from") or _FROM, text(args, "send_to") or _TO
    if not (_HOUR.match(start) and _HOUR.match(end)) or start >= end:
        raise _Refused("send_from and send_to are times as HH:MM, send_from the earlier.")
    try:
        rep = (
            zoneinfo.ZoneInfo(str(args["timezone"]))
            if args.get("timezone")
            else config.rep_timezone()
        )
    except (zoneinfo.ZoneInfoNotFoundError, ValueError) as error:
        raise _Refused("Choose a valid named sending timezone.") from error
    zone = instantly_zone(rep or zoneinfo.ZoneInfo("UTC"), context.clock())
    if zone is None:
        raise _Refused(f"Instantly has no timezone that keeps {rep}'s clock.")
    when = f"{_days_words(days)} {start}-{end}"
    if rep is None:
        sends = f"{when} UTC, as the user's timezone isn't known (Instantly's {zone})"
    elif rep.key == zone:
        sends = f"{when} in the user's timezone, {zone}"
    else:
        sends = f"{when} in the user's timezone, {rep.key} (Instantly's {zone})"
    return Schedule(days, start, end, zone), sends


def _days_words(days: tuple[str, ...]) -> str:
    """The days as the rep reads them: "Mon-Fri" for a run of days, else "Mon, Wed"."""
    week = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
    ordered = [day for day in week if day in days]
    places = [week.index(day) for day in ordered]
    if len(ordered) > 2 and places == list(range(places[0], places[0] + len(places))):
        return f"{ordered[0].title()}-{ordered[-1].title()}"
    return ", ".join(day.title() for day in ordered)


def _chosen(args: JsonObject, accounts: list[SendingAccount], reach: Reach) -> list[str]:
    """The sending accounts the rep chose, as Instantly names them; empty when none were
    given. Raises _Refused naming any the workspace doesn't have."""
    if not accounts:
        raise _Refused(
            f"{reach.connection.name} has no sending accounts in Instantly, so no campaign was"
            " made. The user adds one in Instantly first."
        )
    known = {account.email.casefold(): account.email for account in accounts}
    given = addresses(args, "sending_accounts")
    unknown = [email for email in given if email.casefold() not in known]
    if unknown:
        listed = ", ".join(account.email for account in accounts)
        raise _Refused(
            f"{', '.join(unknown)} isn't a sending account in {reach.connection.name}; it has:"
            f" {listed}. Nothing was made."
        )
    return list(dict.fromkeys(known[email.casefold()] for email in given))


def _ask_for_accounts(reach: Reach, accounts: list[SendingAccount]) -> str:
    message = (
        "Nothing was made yet: ask the user which sending accounts the campaign sends from, then"
        " call again with sending_accounts."
    )
    found = [{"email": account.email, "status": account.status} for account in accounts]
    result = {"workspace": reach.connection.name, "sending_accounts": found, "message": message}
    return json.dumps(result, ensure_ascii=False)


def _skipped(rows: _Sorted, added: Added, adding: list[ProspectRow]) -> list[JsonObject]:
    """Who wasn't put in the campaign, by why: a count and the first few names for each."""
    skipped: list[JsonObject] = []
    instantlys = [(reason, n) for reason, n in added.not_added.items() if n]
    not_added = [adding[place] for place in added.left if place < len(adding)]
    for reason, n in instantlys:
        entry: JsonObject = {"why": WHY_NOT_ADDED[reason], "count": n}
        if len(instantlys) == 1:
            entry["people"] = _names(not_added)
        skipped.append(entry)
    if len(instantlys) > 1:
        skipped.append(
            {"why": "not added by Instantly", "count": len(not_added)}
            | {"people": _names(not_added)}
        )
    for why, left in (
        ("left out by the user", rows.left_out),
        ("without an email", rows.without_email),
    ):
        if left:
            skipped.append({"why": why, "count": len(left), "people": _names(left)})
    return skipped


def _skipped_words(entry: JsonObject) -> str:
    people = cast(list[str], entry.get("people") or [])
    named = (
        f" ({', '.join(people)}{', …' if entry['count'] > len(people) else ''})" if people else ""
    )
    return f"{entry['count']} {entry['why']}{named}"


def _names(rows: list[ProspectRow]) -> list[str]:
    return [row.prospect.name for row in rows[:_NAMED]]


def _stopped(
    result: JsonObject, made_words: str, stopped: AddingStopped, listed: ProspectList
) -> str:
    cause = stopped.cause
    why = str(cause) if isinstance(cause, ProviderError) else "Instantly stopped answering."
    message = (
        f"{made_words} Adding people from “{listed.name}” stopped after"
        f" {counted(stopped.added.added, 'person', 'people')}: {why} Check the campaign's leads"
        " in Instantly before adding the rest."
    )
    return tool_error(message, **(result | {"added": stopped.added.added, "uncertain": True}))


_SCHEMA: JsonObject = {
    "description": (
        "Put a prospect list into a new campaign in the user's Instantly, made paused: nothing"
        " is sent until the user approves its Launch card. Requested scoped preparation runs "
        "without another card. "
        + USES_CREDITS
        + " Write the sequence first (the first email and its"
        " follow-ups, in the user's voice) and give the sending accounts the user chose; without"
        " them, this answers which accounts the workspace has, to ask the user. The campaign is"
        f" named “{PREFIX}<name>”, sends Mon-Fri {_FROM}-{_TO} in the user's timezone and"
        f" {_A_DAY_EACH} emails a day per sending account unless asked otherwise, and stops a"
        " person's follow-ups when they reply. The list's kept people with an email are added;"
        " anyone already in a campaign or list in the workspace, anyone the user left out and"
        " rows without an email are skipped. Returns the paused campaign's id, status,"
        " sending accounts and schedule, how many people were added and who was skipped and"
        " why. Not for launching it: that is LaunchInstantlyCampaign's card."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "list": {"type": "string", "description": "The prospect list's id or name."},
            "name": {"type": "string", "description": f"The campaign's name, after “{PREFIX}”."},
            "sequence": {
                "type": "array",
                "description": (
                    "The emails, first first. Personalise with Instantly's {{firstName}} and"
                    " {{companyName}}."
                ),
                "items": {
                    "type": "object",
                    "properties": {
                        "subject": {
                            "type": "string",
                            "description": (
                                "Needed on the first email; leave a follow-up's empty to send"
                                " it as a reply in the same thread."
                            ),
                        },
                        "body": {
                            "type": "string",
                            "description": "Plain text; a blank line between paragraphs.",
                        },
                        "then_wait_days": {
                            "type": "integer",
                            "description": f"Days before the next email. Default {_WAIT_DAYS}.",
                        },
                    },
                    "required": ["body"],
                },
            },
            "sending_accounts": {
                "type": "array",
                "items": {"type": "string"},
                "description": "The addresses the user chose to send from.",
            },
            "daily_limit": {
                "type": "integer",
                "description": f"Emails a day in all. Default {_A_DAY_EACH} per sending account.",
            },
            "send_days": {
                "type": "array",
                "items": {
                    "type": "string",
                    "enum": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"],
                },
                "description": "The days it sends on; weekdays if not given.",
            },
            "send_from": {"type": "string", "description": f"HH:MM. Default {_FROM}."},
            "send_to": {"type": "string", "description": f"HH:MM. Default {_TO}."},
            "timezone": {
                "type": "string",
                "description": "Named sending timezone; omitted uses the user timezone.",
            },
            "workspace": WORKSPACE,
        },
        "required": ["list", "name", "sequence"],
    },
}


def _emails_shown(emails: object) -> str | None:
    """Each email of the sequence as it goes: its subject, its words, and the wait after it."""
    if not isinstance(emails, list):
        return None
    sequence = cast(list[JsonObject], emails)
    shown: list[str] = []
    for number, email in enumerate(sequence, 1):
        subject = str(email.get("subject") or "") or "(in the same thread)"
        wait = int(email.get("then_wait_days") or 0)
        after = f"\nThen waits {wait} days" if wait and number < len(sequence) else ""
        shown.append(f"{number}. {subject}\n{email.get('text', '')}{after}")
    return "\n\n".join(shown) or None


def _schedule_shown(schedule: object) -> str | None:
    if not isinstance(schedule, dict):
        return None
    sends = cast(JsonObject, schedule)
    days = ", ".join(str(day).capitalize() for day in cast(list[str], sends.get("days") or []))
    return f"{days}, {sends.get('start')} to {sends.get('end')} ({sends.get('zone')})"


def _people_shown(leads: object) -> str | None:
    if not isinstance(leads, list):
        return None
    return ", ".join(str(lead.get("email")) for lead in cast(list[JsonObject], leads)) or None


# The campaign as Instantly will hold it (the draft and its people as the engine resolved them),
# never only the words the model asked for.
_DRAFT_CARD = ActionCard(
    "Instantly",
    "Make the paused campaign {target.campaign.name}",
    "Create campaign",
    (
        Line("Campaign", "target.campaign.name"),
        Line("Emails", "target.campaign.emails", shown=_emails_shown),
        Line("People", "target.leads", shown=_people_shown),
        Line("Sends from", "target.campaign.accounts"),
        Line("Schedule", "target.campaign.schedule", shown=_schedule_shown),
        Line("Daily limit", "target.campaign.daily_limit"),
        Line("Stops on a reply", "target.campaign.stop_on_reply"),
    ),
    tuple(_SCHEMA["parameters"]["properties"]) + ("review_digest",),
)

register(
    "CreateInstantlyCampaign",
    _SCHEMA,
    instantly_draft_campaign,
    needs=Account("instantly"),
    card=_DRAFT_CARD,
    namespace="instantly",
    step=Step(
        ("draft", "an Instantly campaign"),
        atlas_mailboxes=("make", "a campaign from your Atlas mailboxes"),
    ),
    effects=Effects(makes_card=True, acts=True, emails_a_list=True),
    row=("Draft campaigns", "changes"),
    target=CHOSEN_WORKSPACE,
)


async def _review_campaign(
    args: JsonObject,
    context: ToolContext,
    listed: ProspectList,
    rows: _Sorted,
    reach: Reach,
    draft: Draft,
) -> str | None:
    """Review a paused external campaign, rejecting changed recipients or defaults at Create
    campaign."""
    leads = _leads(rows.adding, context)
    digest = hashlib.sha256(json.dumps([asdict(draft), leads], sort_keys=True).encode()).hexdigest()
    if context.reviewed_card_id:
        if digest != args.get("review_digest"):
            return tool_error("The campaign or prospect list changed. Prepare a fresh card.")
    else:
        scoped = await within_scope("CreateInstantlyCampaign", args, context)
        if isinstance(scoped, str):
            return tool_error(scoped)
        from atlas.tools.action_review import propose

        return propose(
            "CreateInstantlyCampaign",
            {
                **args,
                "workspace": reach.connection.id,
                "list": listed.id,
                "sending_accounts": list(draft.accounts),
                "review_digest": digest,
            },
            replace(scoped, action_evidence={"campaign": asdict(draft), "leads": leads}),
            account=reach.connection.name,
        )
    return None


def _leads(rows: list[ProspectRow], context: ToolContext) -> list[JsonObject]:
    if context.campaign_leads is None:
        return [lead(row.prospect) for row in rows]
    return [context.campaign_leads[str(row.row)] for row in rows]
