"""Seed a verify-atlas run with one waiting card of every kind Atlas proposes, plus one card that
went out this month and one that failed, so Needs you, Home, a person's page and What Atlas did
have cards to show without a signed-in account. Mail isn't seeded: the Rolodex only learns the
rep's own address from a connection, so touches (and the routine suggestions they evidence) need
a signed-in mailbox.

Cards are only ever proposed by a model's tool call, so this writes them the way the engine's
proposal does (`approvals.create_card`, then `card_worth.value` for the worth the Rolodex backs).
Every card names connections and a Mac that don't exist: approving one fails with the engine's
own reason and sends nothing anywhere.

The Link purchase is the exception with `--link`, which `$V seed` passes under
`up --fixture productivity`: no Atlas key approves it, the engine's `link.purchases` job follows it
in Link, so it goes on a Link connection with the spend request the fixture's scripted Link holds
(`seeded_link.py`) and makes the job due, as RequestCardPurchase does; it waits as a real one
does, across an engine restart, and its Cancel cancels it in Link. Without `--link` it names no
connection like the rest, and ends as disconnected the first time the job looks at it (the
engine's next start).

Usage, from the repo root, after seed-rolodex.py (the CRM card's deal is on Acme's page):

    ATLAS_HOME=.verify/<run>/home uv run python .claude/skills/verify-atlas/seed-world.py [--link]

(`$V seed` runs the CSV upload, seed-rolodex.py and this, then reloads the window.)

The cards sit in a new hidden session, as the cards the engine drafts itself (Send the link,
Offer these times) do, so no chat lists it.
"""

import os
import sys
import time
import uuid
from contextlib import closing
from pathlib import Path
from typing import Any

import seeded_link  # beside this file, on the script's path

import atlas.tools  # noqa: F401  a card's area reads its tool's app from the tools, as in the engine
from atlas import config
from atlas.approvals import card_worth
from atlas.integrations import tokens
from atlas.store import approvals, connections, db, jobs, purchases, sessions

# Writes test data, so only into the profile ATLAS_HOME names: never the developer's own
# ~/.atlas, where atlas.paths falls back when ATLAS_HOME is unset (it once seeded 19 cards there).
_HOME = os.environ.get("ATLAS_HOME", "").strip()
if not _HOME or Path(_HOME).expanduser().resolve() == (Path.home() / ".atlas").resolve():
    sys.exit("Set ATLAS_HOME to a run's profile (.verify/<run>/home); this never writes ~/.atlas.")

ACCOUNT = "dana@northwind.io"
MAC = "Seeded Mac"
NOWHERE = "seeded-connection"
NO_MAC = "seeded-mac"
LINK = "--link" in sys.argv[1:]

type Json = dict[str, Any]

TICKET: Json = {
    "item": "SaaStr Annual 2027 ticket",
    "merchant": "SaaStr",
    "merchant_url": "https://www.saastrannual.com",
    "amount": {"amount_minor": 39900, "currency": "USD", "display": "$399.00"},
    "line_items": [
        {"quantity": 1, "name": "SaaStr Annual 2027 ticket", "unit_amount": {"display": "$399.00"}}
    ],
    "test": False,
}

# (kind, connection, account, summary, payload), newest last.
WAITING: list[tuple[approvals.CardKind, str | None, str, str, Json]] = [
    (
        # A tool's write, read by its declared card (`tools.action_cards`): Notion's edit says
        # "Update page" and shows the text before and after.
        "tool.action",
        NOWHERE,
        "Northwind Notion",
        "Edit a Notion page: Acme pilot plan",
        {
            "tool": "EditNotionPage",
            "arguments": {
                "page_id": "Acme pilot plan",
                "old_text": "Kickoff: to be set",
                "new_text": "Kickoff: Thursday at 2",
            },
            "context": None,
        },
    ),
    (
        "finance.buy",
        NOWHERE,
        ACCOUNT,
        "Buy SaaStr Annual 2027 ticket from SaaStr for $399.00 with your Ramp Agent Card",
        {
            **TICKET,
            "provider": "ramp",
            "app": "Ramp",
            "card": {"id": "card-ramp", "name": "Ramp Agent Card (Events)"},
            "pay_with": ["Ramp Agent Card (Events)"],
        },
    ),
    (
        "finance.buy",
        NOWHERE,
        ACCOUNT,
        "Buy SaaStr Annual 2027 ticket from SaaStr for $399.00 with Visa ending 4242",
        {
            **TICKET,
            "provider": "link",
            "app": "Link",
            "card": {"id": "card-link", "brand": "Visa", "last4": "4242"},
            "pay_with": ["Visa ending 4242"],
        },
    ),
    (
        "finance.write",
        NOWHERE,
        ACCOUNT,
        "Set the memo on NOBU MALIBU, $184.50 on Oct 11",
        {
            "app": "Brex",
            "action": "memo_set",
            "lines": [
                ["Merchant", "NOBU MALIBU"],
                ["Memo now", "None"],
                ["New memo", "Dinner with Acme (Priya Shah)"],
            ],
            "money": {"amount_minor": 18450, "currency": "USD", "display": "$184.50"},
            "warnings": [],
        },
    ),
    (
        "browser.send",
        None,
        "www.linkedin.com",
        "LinkedIn InMail to Rosa Lima",
        {
            # The site's own name, as `ProposeElementClick` keeps it for a page on that site.
            "site": "LinkedIn",
            "parked_id": "parked-seeded",
            "url": "https://www.linkedin.com/sales/inbox/compose",
            "title": "Message Rosa Lima",
            "button": "Send",
            "fields": [
                {"label": "Subject", "value": "Wingtip's reporting season"},
                {"label": "Message", "value": "Hi Rosa, worth a call about Wingtip's reporting?"},
            ],
        },
    ),
    (
        "app.launch",
        NOWHERE,
        ACCOUNT,
        "Run Start-Sequence in Hunter",
        {
            "app": "Hunter",
            "action": "Start-Sequence",
            "called": "sequence",
            "campaign": "42",
            "people": None,
            "arguments": {"id": "42"},
            # As a proposal names it, from Hunter's Get-Sequence read (`propose_launch`).
            "names": {"42": "Sustainability heads follow-up"},
        },
    ),
    (
        "instantly.send",
        NOWHERE,
        "Northwind Outbound",
        "Launch “Atlas: Sustainability heads” in Northwind Outbound",
        {
            "action": "launch",
            "workspace": "Northwind Outbound",
            "campaign": "Atlas: Sustainability heads",
            "campaign_id": "camp-seeded",
            "status": "draft",
            "people": 38,
            "left_out": [],
            "emails": [
                {
                    "variants": [{"subject": "Carbon reporting", "text": "Hi {{firstName}}, ..."}],
                    "then_wait_days": 3,
                }
            ],
            "cc": [],
            "bcc": [],
            "sending_accounts": ["dana@northwind-mail.com"],
            "schedule": ["Mon,Tue,Wed,Thu,Fri 09:00-17:00 America/New_York"],
            "daily_limit": 40,
            "stop_on_reply": True,
            "as_proposed": {},
        },
    ),
    (
        "credits.spend",
        NOWHERE,
        ACCOUNT,
        "Run Email-Finder in Hunter",
        {
            "work": "app.action",
            "app": "Hunter",
            "action": "Email-Finder",
            "arguments": {"domain": "fourthcoffee.com", "full_name": "Anna Weber"},
            "estimated_credits": 1,
            "up_to": True,
            "balance": 2380,
        },
    ),
    (
        "credits.spend",
        NOWHERE,
        ACCOUNT,
        "Get emails from Apollo for “Sustainability heads”",
        {
            "work": "apollo.emails",
            "app": "Apollo",
            "action": "Get work emails",
            "prospect_list": "Sustainability heads",
            "count": 40,
            "most": 64,
            "unit": "people",
            "credits_each": 1.0,
            "estimated_credits": 40.0,
            "balance": 1250.0,
        },
    ),
    (
        "google.request",
        NOWHERE,
        ACCOUNT,
        "Add a task: Call Priya about the security review",
        {
            "method": "tasks.tasks.insert",
            "url": "https://tasks.googleapis.com/tasks/v1/lists/@default/tasks",
            "query": {},
            "body": {"title": "Call Priya about the security review"},
        },
    ),
    (
        "imessage.send",
        NO_MAC,
        MAC,
        "Text to Acme deal",
        {
            "conversation": "Acme deal",
            "group": True,
            "people": ["+15551234567", "priya@acme.com"],
            "replying_to": None,
            "chat_id": "chat-seeded",
            "to": "Acme deal",
            "text": "Sending it now, Priya.",
        },
    ),
    (
        "notes.append",
        NO_MAC,
        MAC,
        "Add to “Acme call” in Notes",
        {
            "note_id": "note-seeded",
            "title": "Acme call",
            "folder": "Deals",
            "account": "iCloud",
            "shared": None,
            "text": "Next: send the security questionnaire answers by Wednesday.",
        },
    ),
    (
        "crm.change",
        NOWHERE,
        ACCOUNT,
        "Change Acme pilot in HubSpot: stage to Contract sent",
        {
            "crm": "HubSpot",
            "subject": "deal",
            "word": "deal",
            "crm_id": "18273645",
            "name": "Acme pilot",
            "old": {"stage": "Proposal"},
            "stage": "Contract sent",
            "note": "Priya signs Thursday, after the security review.",
            "stages": ["Proposal", "Contract sent", "Closed won"],
        },
    ),
    (
        "slack.send",
        NOWHERE,
        ACCOUNT,
        "Slack to #deals: Acme pilot update",
        {
            "workspace": "Northwind",
            "workspace_address": "northwind.slack.com",
            "destination": {
                "channel_id": "C0DEALS",
                "label": "#deals",
                "kind": "channel",
                "shared": False,
                "members": 6,
            },
            "thread": None,
            "text": "Acme pilot: kickoff held, security review Thursday.",
            "people": {},
            "channels": {},
            "files": [],
        },
    ),
    (
        "calendar.change",
        NOWHERE,
        ACCOUNT,
        "Invite elena@contoso.com: Contoso expansion",
        {
            "action": "create",
            "title": "Contoso expansion",
            "start": "2026-10-20T11:00:00+00:00",
            "end": "2026-10-20T11:30:00+00:00",
            "attendees": ["elena@contoso.com"],
            "location": "",
            "description": "Numbers for 40 more seats.",
            "add_meet": True,
        },
    ),
    (
        "email.send",
        NOWHERE,
        ACCOUNT,
        "Email to marcus@globex.com: Globex renewal: revised terms",
        {
            "to": ["marcus@globex.com"],
            "cc": [],
            "bcc": [],
            "subject": "Globex renewal: revised terms",
            "body": "Hi Marcus,\n\nThe revised renewal terms are attached.\n\nBest,\nDana",
            "attachments": [],
        },
    ),
    (
        "email.send",
        NOWHERE,
        ACCOUNT,
        "Email to priya@acme.com: Acme pilot: security review",
        {
            "to": ["priya@acme.com"],
            "cc": [],
            "bcc": [],
            "subject": "Acme pilot: security review",
            "body": "Hi Priya,\n\nThursday at 2 works for the security review.\n\nBest,\nDana",
            "attachments": [],
        },
    ),
]


def propose(
    database: Any, session_id: str, at: float, card: tuple[Any, ...], call: int
) -> approvals.Card:
    kind, connection, account, summary, payload = card
    if kind == "crm.change":
        # The Rolodex's twin of the CRM's deal: the deal on its company's page (seed-rolodex.py).
        payload = {**payload, "subject_id": f"companies/acme.md#{payload['name']}"}
    made = approvals.create_card(
        database,
        session_id=session_id,
        tool_call_id=f"seeded-{call}",
        connection_id=connection,
        account=account,
        kind=kind,
        payload=payload,
        summary=summary,
        now=at,
    )
    card_worth.value(database, made)
    return made


def in_link(database: Any, now: float, card: tuple[Any, ...]) -> tuple[Any, ...]:
    """The Link purchase on the user's Link account (switched on and connected here, signed in as
    `seeded_link.TOKENS`) and waiting on its spend request in Link; any other card as it is."""
    kind, _, account, summary, payload = card
    if kind != "finance.buy" or payload["provider"] != "link":
        return card
    config.save_value("finance", {"providers": {"link": True}})
    link = connections.save_connection(
        database,
        provider="link",
        address=seeded_link.ADDRESS,
        name=seeded_link.NAME,
        scopes=seeded_link.TOKENS.scopes,
        now=now,
    )
    tokens.save_tokens(link.id, seeded_link.TOKENS)
    waits = {
        **payload,
        "card": {**payload["card"], "id": seeded_link.CARD_ID},
        "spend_request": seeded_link.SPEND_REQUEST,
        "link_status": "pending_approval",
    }
    return (kind, link.id, account, summary, waits)


def main() -> None:
    now = time.time()
    session_id = uuid.uuid4().hex
    with closing(db.connect()) as database:
        sessions.create_session(
            database,
            session_id,
            source="job",
            model=config.language_model().model,
            now=now - 4 * 3600,
        )
        # Went out earlier today: an email to Priya on the Acme pilot (Grow on Home's month line
        # and a receipt in What Atlas did), and a Slack message that failed with why.
        sent = propose(
            database,
            session_id,
            now - 3 * 3600,
            (
                "email.send",
                NOWHERE,
                ACCOUNT,
                "Email to priya@acme.com: Acme pilot: pricing",
                {
                    "to": ["priya@acme.com"],
                    "cc": [],
                    "bcc": [],
                    "subject": "Acme pilot: pricing",
                    "body": "Hi Priya,\n\nPricing for the pilot is attached.\n\nDana",
                    "attachments": [],
                },
            ),
            0,
        )
        approvals.start_sending(database, sent.id, sent.payload, now=now - 3 * 3600, by="pressed")
        approvals.finish(database, sent.id, "sent", result_id="seeded-message")
        failed = propose(
            database,
            session_id,
            now - 2 * 3600,
            (
                "slack.send",
                NOWHERE,
                ACCOUNT,
                "Slack to #deals: Globex renewal note",
                {**WAITING[13][4], "text": "Globex renewal: terms sent to Marcus."},
            ),
            1,
        )
        approvals.start_sending(
            database, failed.id, failed.payload, now=now - 2 * 3600, by="pressed"
        )
        approvals.finish(database, failed.id, "failed", problem="Slack isn't connected any more.")
        waiting = [in_link(database, now, card) for card in WAITING] if LINK else WAITING
        for call, card in enumerate(waiting, start=2):
            propose(database, session_id, now - (len(WAITING) - call) * 60, card, call)
        if LINK:
            jobs.set_due_now(database, purchases.JOB, now=now)
    print(f"seeded {len(WAITING)} waiting cards, 1 sent and 1 failed in session {session_id}")


if __name__ == "__main__":
    main()
