"""Campaigns Atlas runs (Stackless, `.scratch/stackless/spec.md`): the first campaign planned in
the task family of an accepted Sales quote that names what it sends (the rep's mailbox, the Atlas
mailboxes the quote bought, or those the rep already had that it names; the emails each person
gets and over how long) once it is paid is funded by that quote (`fund`), never by an Atlas
mailbox once it is ending or ended; the quote funds that one campaign alone, so another planned
after it (or once the quote settled) is no campaign Atlas runs. Code adds the footer to every
email it sends, whatever its plan says; the quote and the rep's request authorize sending it with
no other card while the campaign stays within the quote (`authorizing`): its emails from the
rep's mailbox, or making and launching its Instantly campaign in the rep's Atlas-supplied
workspace with the quote's Atlas mailboxes as its only sending accounts (`atlas_run`), which the
gate before a sales card runs reads (`request_scope`), never a tool argument; and the quote
settles once the campaign launches (`launched`), so a lookup after that needs a new quote. The
campaigns sending from given Atlas mailboxes are `sending_from`."""

import json
import sqlite3
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import Any, cast

from atlas.campaign_types import Campaign
from atlas.store import atlas_balance, atlas_mailboxes, campaign_messages, campaigns, tasks
from atlas.store.approvals import Card, find_card
from atlas.store.campaign_lifecycles import CAMPAIGNS
from atlas.store.db import transaction
from atlas.tool_names import DRAFT_EXTERNAL_MESSAGE, current_tool_call


@dataclass(frozen=True)
class Funding:
    """The accepted Sales quote a campaign Atlas runs is paid by, and what it named: who it's for,
    the rep's mailbox it sends from ("" when Atlas mailboxes send it) and its connection (for
    Atlas mailboxes, the Atlas-supplied workspace they were bought in), how many emails each
    person gets over how many days, the most people it reaches (its largest recipient line),
    and when Atlas mailboxes send it the addresses of those still the rep's to send from: the ones
    the quote bought, or the ones the rep already had that it names, never one ending or ended."""

    quote_id: str
    who: str
    mailbox: str
    connection_id: str
    emails: int
    over_days: int
    people: int
    atlas_mailboxes: tuple[str, ...] = ()


def quote_for(database: sqlite3.Connection, task: tasks.Task) -> Funding | None:
    """The accepted Sales quote of `task`'s family (its root and their Subagents) that sends a
    campaign, the newest when there are several; None when the family has none."""
    sending = _sending(database, task)
    return _funding(database, sending[0]) if sending else None


def sends(database: sqlite3.Connection, quote: Card) -> Funding | None:
    """What the accepted Sales quote `quote` names for the campaign it sends; None for a quote
    that sends none (one for data alone)."""
    return _funding(database, quote) if quote.payload.get("sending") else None


def unspent(database: sqlite3.Connection, task: tasks.Task) -> Funding | None:
    """The accepted Sales quote of `task`'s family that a campaign planned now is funded by: the
    newest that sends, isn't settled yet and funds no campaign yet; None when there is none."""
    held = set(atlas_balance.open_holds(database))
    for card in _sending(database, task):
        spoken_for = database.execute(
            "SELECT 1 FROM stackless_campaign_quotes WHERE quote_id = ?", (card.id,)
        ).fetchone()
        if card.id in held and spoken_for is None:
            return _funding(database, card)
    return None


def fund(database: sqlite3.Connection, campaign_id: str, quote_id: str) -> bool:
    """The campaign just planned is the one the quote funds; False, changing nothing, when the
    quote funds another already (two planned at once: the first planned keeps it)."""
    with transaction(database):
        return bool(
            database.execute(
                "INSERT OR IGNORE INTO stackless_campaign_quotes (campaign_id, quote_id)"
                " VALUES (?, ?)",
                (campaign_id, quote_id),
            ).rowcount
        )


def _sending(database: sqlite3.Connection, task: tasks.Task) -> list[Card]:
    """The accepted Sales quotes of `task`'s family that send a campaign, newest first."""
    family = [t.id for t in tasks.with_subagents(database, tasks.root(database, task).id)]
    marks = ",".join("?" for _ in family)
    rows = database.execute(
        "SELECT a.id FROM approvals a JOIN action_reviews r ON r.card_id = a.id"
        f" WHERE a.kind = 'sales.quote' AND a.status = 'sent' AND r.task_id IN ({marks})"
        " ORDER BY a.created_at DESC, a.rowid DESC",
        family,
    ).fetchall()
    found = [find_card(database, quote_id) for (quote_id,) in rows]
    return [card for card in found if card and card.payload.get("sending")]


def _funding(database: sqlite3.Connection, card: Card) -> Funding:
    sends: Mapping[str, Any] = card.payload["sending"]
    people = max(
        (int(line["most"]) for line in card.payload["lines"] if line["step"] in _PEOPLE),
        default=0,
    )
    who, emails, days = str(card.payload["who"]), int(sends["emails"]), int(sends["over_days"])
    if not sends.get("atlas_mailboxes"):
        mailbox, connection = str(sends["mailbox"]), str(sends["connection_id"])
        return Funding(card.id, who, mailbox, connection, emails, days, people)
    if sends.get("owned") is not None:
        mine = atlas_mailboxes.of_addresses(database, cast(list[str], sends["owned"]))
        connection = str(sends["connection_id"])
    else:
        order = atlas_mailboxes.order_of(database, card.id)
        mine = atlas_mailboxes.mailboxes(database, order.id) if order else []
        connection = order.connection_id if order else ""
    # An ending or ended mailbox sends nothing more.
    addresses = tuple(m.address for m in mine if m.state in atlas_mailboxes.LIVE)
    return Funding(card.id, who, "", connection, emails, days, people, addresses)


# Job postings and general enrichment never enlarge a campaign's recipient authority.
_PEOPLE = frozenset({"people", "work_emails", "phones", "research_and_writing"})


def funding(database: sqlite3.Connection, campaign: Campaign) -> Funding | None:
    """The quote funding `campaign` (`fund`); None for a campaign Atlas doesn't run (a Stacked
    one, or one planned once its task's quote funded another)."""
    row = database.execute(
        "SELECT quote_id FROM stackless_campaign_quotes WHERE campaign_id = ?", (campaign.id,)
    ).fetchone()
    card = find_card(database, row[0]) if row else None
    if card is None or card.status != "sent" or not card.payload.get("sending"):
        return None
    return _funding(database, card)


def outside(funded: Funding, campaign: Campaign) -> str | None:
    """Why `campaign` isn't the one its quote names, in words; None while it is: sent from the
    quote's mailbox (or only from Atlas mailboxes the quote bought, in their workspace), no more
    emails each than it says over no more days, to no more people."""
    plan = campaign.plan
    accounts = {account.casefold() for account in plan.sender_accounts}
    its_connection = plan.sender_connection_id == funded.connection_id
    if not funded.mailbox and not funded.atlas_mailboxes:
        return "the quote's Atlas mailboxes aren't bought yet, or have ended"
    if funded.atlas_mailboxes:
        bought = {address.casefold() for address in funded.atlas_mailboxes}
        if not its_connection or not accounts or not accounts <= bought:
            return "the quote sends from the Atlas mailboxes it bought"
    elif not its_connection or funded.mailbox.casefold() not in accounts:
        return f"the quote sends from {funded.mailbox}"
    if len(plan.sequence) > funded.emails:
        return f"the quote sends {funded.emails} emails to each person"
    if sum(step.delay_days for step in plan.sequence) > funded.over_days:
        return f"the quote sends them over {funded.over_days} days"
    if plan.desired_count > funded.people:
        return f"the quote reaches {funded.people} people"
    return None


def from_atlas_mailboxes(database: sqlite3.Connection, campaign: Campaign) -> Funding | None:
    """The quote funding `campaign` when the campaign sends from that quote's Atlas mailboxes
    within it; None otherwise (a Stacked campaign, one from the rep's own mailbox, or one outside
    its quote)."""
    funded = funding(database, campaign)
    if funded is None or not funded.atlas_mailboxes or outside(funded, campaign):
        return None
    return funded


def atlas_run(database: sqlite3.Connection, call_id: str) -> tuple[Campaign, Funding] | None:
    """The campaign whose operation `call_id` is (made by its dispatcher, never by the model's
    own call), and its quote, when it sends from the quote's Atlas mailboxes within it: only
    such a call reaches the rep's Atlas-supplied workspace. None otherwise."""
    operation = _operation(database, call_id)
    campaign = campaigns.find(database, operation[0]) if operation else None
    funded = from_atlas_mailboxes(database, campaign) if campaign else None
    return (campaign, funded) if campaign and funded else None


def funded_send(database: sqlite3.Connection, call_id: str) -> tuple[Campaign, Funding] | None:
    """The campaign Atlas runs whose email the campaign operation `call_id` sends, and its quote;
    None when `call_id` sends no such email (the model's own call, or a Stacked campaign's)."""
    operation = _operation(database, call_id, DRAFT_EXTERNAL_MESSAGE)
    campaign = campaigns.find(database, operation[0]) if operation else None
    funded = funding(database, campaign) if campaign else None
    return (campaign, funded) if campaign and funded else None


def authorizing(
    database: sqlite3.Connection,
    call_id: str,
    kind: str,
    effect: Mapping[str, Any],
    connection_id: str | None = None,
) -> dict[str, Any] | None:
    """The accepted quote, as the gate before a sales card runs reads it, when the exact effect
    (of a card in `connection_id`) is one its quote covers for a campaign Atlas runs: an email
    sent by campaign operation `call_id` from the quote's mailbox to that operation's own
    recipient; or making or launching the campaign's Instantly campaign by that operation in the
    Atlas-supplied workspace the quote's Atlas mailboxes were bought in, sending from them alone.
    The campaign within the quote either way. None otherwise, which leaves the card for the user's
    click."""
    if kind == "email.send":
        return _email_authorized(database, call_id, effect)
    run = atlas_run(database, call_id) if kind in _INSTANTLY else None
    if run is None:
        return None
    campaign, funded = run
    workspace: object
    accounts: object
    if kind == "tool.action":
        if effect.get("tool") != _INSTANTLY[kind]:
            return None
        given = effect.get("arguments")
        arguments: Mapping[str, Any] = (
            cast(Mapping[str, Any], given) if isinstance(given, dict) else {}
        )
        workspace, accounts = arguments.get("workspace"), arguments.get("sending_accounts")
    else:
        if effect.get("action") != "launch":
            return None
        workspace, accounts = connection_id, effect.get("sending_accounts")
    bought = {address.casefold() for address in funded.atlas_mailboxes}
    sending = set(_addresses(accounts))
    if workspace != funded.connection_id or not sending or not sending <= bought:
        return None
    return {**_quote(funded, campaign), "sending_accounts": list(funded.atlas_mailboxes)}


# The Instantly cards of a campaign Atlas runs from Atlas mailboxes, and the tool each one is.
_INSTANTLY = {"tool.action": "CreateInstantlyCampaign", "instantly.send": "LaunchInstantlyCampaign"}


def _email_authorized(
    database: sqlite3.Connection, call_id: str, effect: Mapping[str, Any]
) -> dict[str, Any] | None:
    operation = _operation(database, call_id, DRAFT_EXTERNAL_MESSAGE)
    sent = funded_send(database, call_id) if operation else None
    if operation is None or sent is None:
        return None
    campaign, funded = sent
    arguments = operation[1]
    if (
        funded.atlas_mailboxes
        or outside(funded, campaign)
        or _addresses(arguments.get("to")) != _addresses(effect.get("to"))
        or effect.get("cc")
        or effect.get("bcc")
        or str(arguments.get("account", "")).casefold() != funded.mailbox.casefold()
    ):
        return None
    return _quote(funded, campaign)


def _quote(funded: Funding, campaign: Campaign) -> dict[str, Any]:
    """The quote as the gate before a sales card runs reads it."""
    sender = (
        f"the quote's {len(funded.atlas_mailboxes)} Atlas mailboxes"
        if funded.atlas_mailboxes
        else funded.mailbox
    )
    return {
        "quote_id": funded.quote_id,
        "who": funded.who,
        "sender": sender,
        "emails_each": funded.emails,
        "over_days": funded.over_days,
        "people": funded.people,
        "campaign": campaign.plan.name,
    }


def launched(database: sqlite3.Connection, quote_id: str) -> bool:
    """Whether the campaign the quote funds has launched: an email of it has gone (its mailbox
    accepted it), or its Instantly campaign started sending (its launch went through)."""
    row = database.execute(
        "SELECT campaign_id FROM stackless_campaign_quotes WHERE quote_id = ?", (quote_id,)
    ).fetchone()
    if row is None:
        return False
    return bool(campaign_messages.accepted(database, row[0])) or _provider_launched(
        database, row[0]
    )


def sending_from(database: sqlite3.Connection, addresses: Collection[str]) -> list[Campaign]:
    """The campaigns Atlas runs from Atlas mailboxes that send from any of `addresses` and have
    neither stopped nor finished, oldest first: what must pause when those mailboxes end."""
    wanted = {address.casefold() for address in addresses}
    rows = database.execute(
        f"SELECT id FROM campaigns WHERE status NOT IN {CAMPAIGNS.sql('stopped_or_completed')}"
        " ORDER BY created_at, rowid"
    ).fetchall()
    found = [
        campaign for (campaign_id,) in rows if (campaign := campaigns.find(database, campaign_id))
    ]
    return [
        campaign
        for campaign in found
        if wanted & {account.casefold() for account in campaign.plan.sender_accounts}
        and from_atlas_mailboxes(database, campaign)
    ]


def _provider_launched(database: sqlite3.Connection, campaign_id: str) -> bool:
    """Whether the campaign's Instantly campaign was launched: its launch went through."""
    row = database.execute(
        "SELECT 1 FROM campaign_providers p JOIN campaign_operations o"
        " ON o.id = p.launch_operation_id WHERE p.campaign_id = ? AND o.status = 'completed'"
        " AND json_extract(o.result_json, '$.status') = 'sent'",
        (campaign_id,),
    ).fetchone()
    return row is not None


def _operation(
    database: sqlite3.Connection, call_id: str, tool: str | None = None
) -> tuple[str, dict[str, Any]] | None:
    """The campaign and the exact arguments of the campaign operation `call_id` (of `tool`, when
    given); None when it is no campaign operation. One kept before its tool was renamed reads as
    the tool it calls now (`atlas.tool_names`)."""
    row = database.execute(
        "SELECT campaign_id, tool, arguments_json FROM campaign_operations WHERE call_id = ?",
        (call_id,),
    ).fetchone()
    if row is None:
        return None
    name, arguments = current_tool_call(str(row[1]), json.loads(row[2]))
    return (str(row[0]), arguments) if tool is None or name == tool else None


def _addresses(value: object) -> list[str]:
    listed = cast(list[object], value) if isinstance(value, list) else []
    return [str(each).casefold() for each in listed]
