"""`ProposeSalesQuote` (chat and a routine's run): Atlas offers to do a piece of sales work itself,
on a Quote card (`approvals.sales_quotes`). The model gives the plan, who it is for and each step
with how many at most, and for a campaign Atlas runs what it sends (which of the user's connected
mailboxes, or with none named the Atlas mailboxes the quote buys, else those the user already has,
bought on an earlier quote; how many emails each person gets over how many days); the engine prices
it from the server's price list, so a figure in the call is never used, and adds the footer from the
user's business address, asking for that once when it has none (`SaveBusinessAddress`). Atlas
mailboxes (how many, for how many months) are priced by the supplier's price check of the exact
order (`mailbox_quotes.offer`), where they are switched on. Nothing is set aside, looked up or
bought before the rep's Pay and start; once they press it, the task carries on by itself. Offered
only where Atlas's own lookups are switched on (`blitz.lookups_configured`)."""

import json
from typing import cast

from atlas import config
from atlas.approvals import mailbox_quotes
from atlas.approvals.sales_quotes import (
    NEEDS_ADDRESS,
    PLANNED,
    PayingNow,
    QuoteRefused,
    atlas_mailboxes,
    atlas_sending,
    dollars,
    held_back,
    months,
    owned_sending,
    paying_now,
    priced,
    propose,
    sending,
)
from atlas.business_address import business_address
from atlas.connections.reach import atlas_supplied
from atlas.integrations.blitz import lookups_configured
from atlas.store import atlas_balance
from atlas.store import atlas_mailboxes as store_mailboxes
from atlas.tools.arguments import text
from atlas.tools.connected import reachable_from, using
from atlas.tools.proposed_cards import ProposedCard, proposes
from atlas.tools.registry import Effects, JsonObject, ToolContext, register, tool_error
from atlas.tools.toolsets import GET_DYNAMIC_TOOLS

UNAVAILABLE = "Atlas's own lookups aren't switched on for this user, so there's nothing to quote."
# What each step does, said to the model, and what it finds with the tool that does it once the
# rep pays (Research and writing has no tool: it's Atlas's own work).
_DOING: dict[str, tuple[str, str, str | None]] = {
    "companies": ("finding up to {most:,} companies", "the companies", "FindProspectCompanies"),
    "people": ("finding up to {most:,} people", "the people", "FindProspects"),
    "work_emails": (
        "finding work emails for up to {most:,} people",
        "the emails",
        "FindProspectEmails",
    ),
    "phones": ("finding US phones for up to {most:,} people", "the phones", "FindProspectPhones"),
    "jobs": ("finding up to {most:,} job postings", "the jobs", "FindPartnerJobs"),
    "enrichment": (
        "enriching up to {most:,} records",
        "the requested enrichment",
        GET_DYNAMIC_TOOLS,
    ),
    "mailboxes": ("buying {most:,} Atlas mailboxes for {months}", "", None),
    "domains": ("{most:,} mailbox domains for them", "", None),
    "research_and_writing": ("researching and writing to up to {most:,} people", "", None),
}


async def sales_quote(args: JsonObject, context: ToolContext) -> str:
    prices = config.price_list()
    if prices is None or not lookups_configured():
        return tool_error(UNAVAILABLE)
    who = text(args, "who")
    if who is None:
        return tool_error("Say who it's for, in one line, such as “The 25 people you listed”.")
    asked = args.get("mailboxes")
    plan = _plan(args, mailboxes=asked is not None)
    if isinstance(plan, str):
        return tool_error(plan)
    available = atlas_balance.read(context.database).available
    now = context.clock().timestamp()
    try:
        sends = _sending(args.get("sending"), context, buys_mailboxes=asked is not None)
        if sends is not None and business_address() is None:
            return json.dumps({"needs_business_address": True, "message": NEEDS_ADDRESS})
        boxes = await _mailboxes(asked, context, prices, now)
        payload = priced(
            who, plan, prices, available=available, now=now, sending=sends, mailboxes=boxes
        )
    except QuoteRefused as refused:
        return tool_error(str(refused))
    card = propose(
        context.database,
        session_id=context.session_id,
        tool_call_id=context.tool_call_id,
        payload=payload,
        now=now,
    )
    paying = paying_now(context.database, now)
    return proposes(
        ProposedCard(card.id), json.dumps({"approval_id": card.id, **_proposed(payload, paying)})
    )


def _plan(args: JsonObject, *, mailboxes: bool) -> list[tuple[str, int]] | str:
    """Each step and how many at most, as the model wrote them; anything else in a line (a price,
    a total) is left out. None at all is a plan only for a quote of `mailboxes`. Why not, for the
    model, when the plan can't be quoted."""
    most_allowed = config.prospects().max_per_list
    written = args.get("lines")
    plan: list[tuple[str, int]] = []
    for each in cast(list[object], written) if isinstance(written, list) else []:
        line = cast(JsonObject, each) if isinstance(each, dict) else {}
        step, most = line.get("step"), line.get("most")
        if not isinstance(step, str) or step not in PLANNED:
            return f"Each line's step is one of: {', '.join(PLANNED)}."
        if not isinstance(most, int) or isinstance(most, bool) or not 1 <= most <= most_allowed:
            return f"Each line says how many at most: 1 to {most_allowed:,}."
        if any(step == planned for planned, _ in plan):
            return "Give each step once."
        plan.append((step, most))
    if plan or mailboxes:
        return plan
    return "Say what to quote: at least one line, its step and how many at most."


async def _mailboxes(
    asked: object, context: ToolContext, prices: config.PriceList, now: float
) -> JsonObject | None:
    """The quote's Atlas mailboxes, priced by the price check of the exact order; None for a
    quote that buys none. Raises QuoteRefused, for the model."""
    if asked is None:
        return None
    fields = cast(JsonObject, asked) if isinstance(asked, dict) else {}
    return await mailbox_quotes.offer(
        using(context), fields.get("count"), fields.get("months"), prices, now
    )


def _sending(given: object, context: ToolContext, *, buys_mailboxes: bool) -> JsonObject | None:
    """What the campaign the quote runs sends, from one of the rep's connected mailboxes, or with
    no mailbox named from the Atlas mailboxes the quote buys, else from those the rep already has
    that haven't ended; None for a quote that sends nothing. Raises QuoteRefused, for the model,
    for a mailbox the rep hasn't connected, Atlas mailboxes the rep neither has nor buys, or
    counts a campaign plan can't hold."""
    if given is None:
        return None
    fields = cast(JsonObject, given) if isinstance(given, dict) else {}
    mailbox = text(fields, "mailbox") or ""
    if not mailbox and buys_mailboxes:
        return atlas_sending(fields.get("emails"), fields.get("over_days"))
    workspace = atlas_supplied(using(context)) if not mailbox else None
    owned = store_mailboxes.owned(context.database, workspace.connection.id) if workspace else []
    if owned and workspace:
        addresses = [each.address for each in owned]
        connection_id = workspace.connection.id
        return owned_sending(
            addresses, connection_id, fields.get("emails"), fields.get("over_days")
        )
    mailboxes = reachable_from(context, "mail")
    reach = next((r for r in mailboxes if r.account.casefold() == mailbox.casefold()), None)
    if reach is None:
        if not mailbox:
            raise QuoteRefused(
                "Say which of the user's connected mailboxes it sends from, or buy Atlas mailboxes"
                " on the quote to send from them."
            )
        if not mailboxes:
            raise QuoteRefused(
                "The user has no Gmail or Outlook connected to send from: ask the user to connect"
                " one on the Connectors page."
            )
        named = ", ".join(r.account for r in mailboxes)
        raise QuoteRefused(f"Send from one of the user's connected mailboxes: {named}.")
    return sending(
        reach.account, reach.connection.id, fields.get("emails"), fields.get("over_days")
    )


def _proposed(payload: JsonObject, paying: PayingNow) -> JsonObject:
    """What the call gives the model: `quoted`, the plan as priced now (with why Pay is held back,
    when it is), `after_payment` for the model, and `message`, which the step above the card shows
    the rep too, so it says
    nothing the card owns: the months and figures change on the card (its months, Change in
    words), and the step's words never do."""
    lines: list[str] = []
    finding: list[str] = []
    bought = cast(JsonObject, payload.get("mailboxes") or {})
    kept = months(int(bought.get("months", 1)))
    for line in payload["lines"]:
        doing, things, tool = _DOING[line["step"]]
        price = int(line["price_each"])
        per = f" a {line['per']}" if line.get("per") else ""
        cost = f" at {dollars(price)} each{per}" if price else ", free"
        lines.append(doing.format(most=int(line["most"]), months=kept) + cost)
        if tool:
            finding.append(f"{things} with {tool}")
    sends = payload.get("sending")
    if sends:
        lines.append(_sending_words(sends, payload))
    quoted = f"{'; '.join(lines)}, up to {dollars(int(payload['maximum']))}."
    if reason := held_back(payload, paying):
        quoted += f" Pay is held back: {reason}"
    return {
        "quoted": quoted,
        "message": "Prepared a Quote card. It waits for your Pay and start.",
        "after_payment": _once_paid(finding, sends).strip(),
    }


def _once_paid(finding: list[str], sends: JsonObject | None) -> str:
    """What this task does once the rep pays, for the model."""
    if not finding:
        return " Once the user pays, Atlas buys the mailboxes and this task carries on."
    listed = ", ".join(finding[:-1]) + " and " + finding[-1] if len(finding) > 1 else finding[0]
    said = f" Once the user pays, this task carries on by itself: find {listed}"
    if not sends:
        return said + "."
    if sends.get("atlas_mailboxes"):
        return (
            f"{said}, then plan the campaign with UpdateCampaign, leaving its sender out (Atlas"
            " sends it from the Atlas mailboxes), write each email of each person's sequence"
            " with UpdateCampaignPerson and launch it with LaunchCampaign, with no other card."
            " Atlas adds the footer to every email itself, so never write one."
        )
    return (
        f"{said}, then plan the campaign from {sends['mailbox']} with UpdateCampaign, write each"
        " person's emails with UpdateCampaignPerson and send them with SendCampaignMessage, with"
        " no other"
        " card. Atlas adds the footer to every email itself, so never write one."
    )


def _sending_words(sends: JsonObject, payload: JsonObject) -> str:
    emails = int(sends["emails"])
    count = "1 email" if emails == 1 else f"{emails:,} emails"
    days = int(sends["over_days"])
    over = "on one day" if days == 0 else "over 1 day" if days == 1 else f"over {days:,} days"
    sender = (
        f"the user's {atlas_mailboxes(payload):,} Atlas mailboxes"
        if sends.get("owned") is not None
        else f"the {atlas_mailboxes(payload):,} Atlas mailboxes it buys"
        if sends.get("atlas_mailboxes")
        else sends["mailbox"]
    )
    return (
        f"sending {count} to each person {over} from {sender}, each ending with the user's"
        " business address and a reply-stop line, which Atlas adds"
    )


_SCHEMA: JsonObject = {
    "description": (
        "Offer Atlas's paid service for the steps the user named no tool of theirs for: it shows"
        " the user a Quote card with each step, the most it can take, its price and the most it"
        " can cost. The engine prices it; never write or estimate a price. Give the plan only."
        " Nothing is spent until the user presses Pay and start; then this task carries on with"
        " what the quote covers and nothing beyond, as your main instructions say. Not for a"
        " step a tool the user connected can do: use that tool instead. Returns the card's"
        " approval id, the plan as priced and the words to tell the user, or that the user's"
        " business address is needed first (SaveBusinessAddress)."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "who": {
                "type": "string",
                "description": "Who it's for, in one line, such as “The 25 people you listed”.",
            },
            "lines": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "step": {
                            "type": "string",
                            "enum": PLANNED,
                            "description": "companies: find companies by industry, size,"
                            " place, funding, keywords or who is hiring. people: find the people"
                            " at them (or anywhere) by title, level and department. work_emails:"
                            " find each person's work email from their LinkedIn profile. phones:"
                            " find US people's phones, only when the user asks for phones."
                            " jobs: find job postings. enrichment: enrich a person/company,"
                            " identify a person from email/phone, resolve a company's domain"
                            " or LinkedIn URL, or read employee distributions; each lookup"
                            " counts once, a miss free. Discover the exact data partner tool."
                            " research_and_writing: researching each person and writing to them,"
                            " free; include it when Atlas will write to them.",
                        },
                        "most": {"type": "integer", "description": "How many at most."},
                    },
                    "required": ["step", "most"],
                },
                "description": "Required. Each step the quote pays for, with how many at most.",
            },
            "sending": {
                "type": "object",
                "description": "For a campaign Atlas runs: which of the user's connected"
                " mailboxes it sends from (none named: the Atlas mailboxes this quote buys, or"
                " buying none the Atlas mailboxes the user already has), how many emails each"
                " person gets and over how many days, as the user said or as you choose when they"
                " didn't. Leave it out when nothing is sent.",
                "properties": {
                    "mailbox": {
                        "type": "string",
                        "description": "The user's own address it sends from; leave it out to send"
                        " from Atlas mailboxes, the ones this quote buys or the user already has.",
                    },
                    "emails": {"type": "integer", "description": "Emails each person gets."},
                    "over_days": {"type": "integer", "description": "Days they go out over."},
                },
                "required": ["emails", "over_days"],
            },
            "mailboxes": {
                "type": "object",
                "description": "New Atlas mailboxes for the user, bought in the user's name for"
                " the months the user pays for: how many, and for how many months, as the user"
                " said or as you choose when they didn't. Leave it out when Atlas buys none. It"
                " never renews the mailboxes the user has: their renewal is a quote of its own.",
                "properties": {
                    "count": {"type": "integer", "description": "How many mailboxes."},
                    "months": {"type": "integer", "description": "For how many months."},
                },
                "required": ["count", "months"],
            },
        },
        "required": ["who", "lines"],
    },
}

register(
    "ProposeSalesQuote",
    _SCHEMA,
    sales_quote,
    check_fn=lookups_configured,
    namespace="atlas",
    step=("prepare", "a quote for your approval"),
    effects=Effects(makes_card=True),
)
