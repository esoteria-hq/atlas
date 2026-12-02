"""Requested CRM changes and explicit review cards through the engine's public RPC interface, over
Maya's HubSpot and the Rolodex pages linking its records."""

import json
from contextlib import closing
from typing import Any

from atlas.store.connections import find_connection, list_connections
from atlas.store.db import connect
from atlas.store.rolodex_pages import Change, write
from atlas.store.rolodex_people import crm_account
from tests.api.rpc import Rpc
from tests.crm_week.hubspot import connect_hubspot
from tests.fakes.fake_hubspot import FakeHubSpot
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation

type Json = dict[str, Any]

PRIYA = "people/priya-shah.md"
DAN = "people/dan-okafor.md"
ACME = "companies/acme.md"
PILOT = f"{ACME}#Acme pilot"


def seed_pages(fake_hubspot: FakeHubSpot) -> str:
    """Maya's HubSpot connected, and the pages a reading of it leaves: Priya (contact 5512, hers),
    Dan (contact 5513, Jordan's) and Acme with the pilot (deal 18273645, hers). The connection's
    id."""
    connection_id = connect_hubspot(fake_hubspot)
    write_pages(
        connection_id,
        priya="contact:5512",
        dan="contact:5513",
        pilot="deal:18273645",
        crm_stage="Presentation scheduled",
    )
    return connection_id


def write_pages(connection_id: str, *, priya: str, dan: str, pilot: str, crm_stage: str) -> None:
    """The pages a reading of Maya's CRM leaves: Priya (hers), Dan (Jordan's) and Acme with the
    pilot (hers), each linked to its record ("contact:5512") in that connection's account."""
    with closing(connect()) as database:
        connection = find_connection(database, connection_id)
    assert connection is not None
    account = crm_account(connection)
    write(
        [
            Change(PRIYA, person("Priya Shah", "priya@acme.com", account, priya, "user")),
            Change(DAN, person("Dan Okafor", "dan@acme.com", account, dan, "teammate")),
            Change(
                ACME,
                "---\n"
                "kind: company\n"
                "name: Acme\n"
                "domains: [acme.com]\n"
                "deals:\n"
                f"  - {{name: Acme pilot, stage: meeting, crm_stage: '{crm_stage}',"
                " amount: 20000, currency: USD, close: 2026-10-30,"
                " people: [people/priya-shah, people/dan-okafor],"
                f" crm: {{account: '{account}', record: '{pilot}', owner: user}}}}\n"
                "updated: 2026-10-09\n"
                "---\n\n# Acme\n\nUncertainties: none.\n",
            ),
        ],
        by="atlas",
        why="reading",
    )


def person(
    name: str, address: str, account: str, record: str, owner: str, company: str = "acme"
) -> str:
    """A person page linked to a CRM record ("contact:5512") in `account`."""
    return (
        "---\n"
        "kind: person\n"
        f"name: {name}\n"
        f"handles: [{address}]\n"
        f"company: companies/{company}\n"
        f"crm: {{account: '{account}', record: '{record}', owner: {owner}}}\n"
        "updated: 2026-10-09\n"
        f"---\n\n# {name}\n\nUncertainties: none.\n"
    )


def run_change(
    fake_openai: FakeOpenAI, rpc: Rpc, arguments: Json, *, needs_approval: bool = False
) -> tuple[str, list[Json]]:
    """A chat run in which the model calls EditCrmRecord once; the session and the run's events.
    `needs_approval`: the user set CRM changes in their HubSpot to Needs approval first, so the
    change waits on its card."""
    if needs_approval:
        with closing(connect()) as database:
            [hubspot] = [c.id for c in list_connections(database) if c.provider == "hubspot"]
        rpc.call(
            "permission_levels.set",
            {"connection_id": hubspot, "action": "EditCrmRecord", "level": "needs_approval"},
        )
    fake_openai.reply(ToolCall("EditCrmRecord", arguments, call_id="call-1"))
    fake_openai.reply("Ready for review." if needs_approval else "The CRM change completed.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Make this CRM change: " + json.dumps(arguments))
    return session_id, events


def card_of(events: list[Json]) -> Json:
    return next(e for e in events if e["type"] == "approval.request")["payload"]["card"]


def updates_until_settled(rpc: Rpc) -> list[Json]:
    """The approval.update events up to the one with a final status."""
    updates: list[Json] = []
    while not updates or updates[-1]["status"] in ("pending", "sending"):
        event = rpc.event()
        if event["type"] == "approval.update":
            updates.append(event["payload"]["card"])
    return updates


def tool_output(fake_openai: FakeOpenAI) -> Json:
    """What EditCrmRecord answered the model in the latest run."""
    item = next(
        item
        for item in conversation(fake_openai.requests[-1])
        if item.get("call_id") == "call-1" and item["type"] == "function_call_output"
    )
    return json.loads(item["output"])
