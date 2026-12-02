"""The paid quote the user accepted, as the Task note reads it: the server's own records of a
Sales quote they pressed Pay and start on (`approvals`, `action_reviews`), its lookups so far
(`sales_quotes`), the campaign it pays for (`stackless_campaigns`) and whether its hold is still
open (`atlas_balance`); never anything a tool argument or source content says."""

import sqlite3
from typing import Any

from atlas.store import atlas_balance, campaigns, sales_quotes, stackless_campaigns, tasks
from atlas.store.approvals import find_card


def accepted_quote(database: sqlite3.Connection, task: tasks.Task) -> dict[str, Any] | None:
    """The newest quote the user accepted in `task`'s family (its root and their Subagents), as
    `quote` describes it; None when they accepted none there."""
    family = [t.id for t in tasks.with_subagents(database, tasks.root(database, task).id)]
    marks = ",".join("?" for _ in family)
    row = database.execute(
        "SELECT a.id FROM approvals a JOIN action_reviews r ON r.card_id = a.id"
        f" WHERE a.kind = 'sales.quote' AND a.status = 'sent' AND r.task_id IN ({marks})"
        " ORDER BY a.created_at DESC, a.rowid DESC LIMIT 1",
        family,
    ).fetchone()
    return quote(database, row[0]) if row else None


def quote(database: sqlite3.Connection, quote_id: str) -> dict[str, Any] | None:
    """The accepted quote `quote_id`: the task it was accepted in, who it's for, each lookup line
    with its most and what is used so far, the campaign it pays for with its sender and limits
    when it sends one, its budget, and its status: "open" (paid, covering its lookups and
    campaign), "launched" (its campaign has launched, so it covers no more lookups) or "settled"
    (ended, covering nothing more). None for no quote the user accepted."""
    card = find_card(database, quote_id)
    if card is None or card.kind != "sales.quote" or card.status != "sent":
        return None
    accepted_in = database.execute(
        "SELECT task_id FROM action_reviews WHERE card_id = ?", (card.id,)
    ).fetchone()
    if card.id not in atlas_balance.open_holds(database):
        status = "settled"
    elif stackless_campaigns.launched(database, card.id):
        status = "launched"
    else:
        status = "open"
    tallies = sales_quotes.tallies(database, card.id)
    described: dict[str, Any] = {
        "quote_id": card.id,
        "accepted_in_task": accepted_in[0] if accepted_in else None,
        "who": card.payload.get("who"),
        "lookups": [_line(line, tallies) for line in card.payload["lines"]],
        "budget": f"${int(card.payload['maximum']) / 1_000_000:,.2f}",
        "status": status,
    }
    if funded := stackless_campaigns.sends(database, card):
        described["campaign"] = {
            "name": _campaign_name(database, card.id),
            "sender": (
                f"the quote's {len(funded.atlas_mailboxes)} Atlas mailboxes"
                if funded.atlas_mailboxes
                else funded.mailbox
            ),
            **(
                {"sending_accounts": list(funded.atlas_mailboxes)} if funded.atlas_mailboxes else {}
            ),
            "emails_each": funded.emails,
            "over_days": funded.over_days,
            "people": funded.people,
        }
    return described


def _line(line: dict[str, Any], tallies: dict[str, sales_quotes.Tally]) -> dict[str, Any]:
    tally = tallies.get(line["step"], sales_quotes.Tally())
    return {
        "step": line["step"],
        "most": int(line["most"]),
        "looked_up": tally.looked_up,
        "found": tally.found,
        "asking": tally.asking,
    }


def _campaign_name(database: sqlite3.Connection, quote_id: str) -> str | None:
    """The name of the campaign the quote pays for; None until one is planned."""
    row = database.execute(
        "SELECT campaign_id FROM stackless_campaign_quotes WHERE quote_id = ?", (quote_id,)
    ).fetchone()
    campaign = campaigns.find(database, row[0]) if row else None
    return campaign.plan.name if campaign else None
