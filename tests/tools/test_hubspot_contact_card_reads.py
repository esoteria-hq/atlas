"""A pending HubSpot contact card uses only the selected connection's matching CRM records."""

import json
import sqlite3
from collections.abc import Callable
from contextlib import closing
from copy import deepcopy
from dataclasses import replace
from datetime import datetime
from typing import Literal

import pytest

from atlas.api.card_views import card_view
from atlas.integrations.providers import Providers
from atlas.integrations.tokens import save_tokens
from atlas.memory.store import MemoryStore
from atlas.store import approvals, connections, sessions, tasks
from atlas.store.db import connect
from atlas.tools.apps_api import apps_api_call
from atlas.tools.registry import JsonObject, ToolContext
from tests.fakes.clock import MovableClock
from tests.fakes.fake_hubspot import FakeHubSpot, HubSpotUser
from tests.fakes.hubspot_crm import company, deal

_CREATE = "crm_contacts__post-/crm/objects/2026-09/contacts_/crm/objects/2026-09-beta/{objectType}"
_COMPANY = (
    "crm_companies__get-/crm/objects/2026-09/companies/{companyId}"
    "_/crm/objects/2026-09-beta/{objectType}/{objectId}"
)
_DEAL = (
    "crm_deals__post-/crm/objects/2026-09/0-3/search_/crm/objects/2026-09-beta/{objectType}/search"
)
_CONTACT = {
    "properties": {
        "firstname": "Avery",
        "lastname": "Quill",
        "email": "avery.quill@paper-kite.example",
        "jobtitle": "Test systems lead",
    },
    "associations": [
        {
            "to": {"id": "210001"},
            "types": [{"associationCategory": "HUBSPOT_DEFINED", "associationTypeId": 279}],
        },
        {
            "to": {"id": "210002"},
            "types": [{"associationCategory": "HUBSPOT_DEFINED", "associationTypeId": 4}],
        },
    ],
}

type Reads = Literal["known", "partial", "missing", "other_account", "other_provider", "other_type"]


async def make_pending_contact(
    database: sqlite3.Connection,
    hubspot: FakeHubSpot,
    clock: Callable[[], datetime],
    reads: Reads,
) -> tuple[approvals.Card, JsonObject]:
    now = clock().timestamp()
    user = HubSpotUser("301", 301, "operator@demo.example")
    selected = connections.save_connection(
        database,
        provider="hubspot",
        address=user.email,
        name="Demo salesperson",
        scopes=(),
        now=now,
        key="demo-hubspot",
    )
    save_tokens(selected.id, hubspot.signed_in(user))
    hubspot.crm.add(
        company("210001", "Paper Kite", "paper-kite.example", modified=clock()),
        deal("210002", "Paper Kite pilot", "qualifiedtobuy", modified=clock()),
    )
    session = "hubspot-card-reads"
    ask = "Read the links and hold the new HubSpot contact for approval."
    sessions.create_session(database, session, source="job", model="fake", now=now)
    message = sessions.add_message(database, session, sessions.Message("user", ask), now=now)
    task = tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction=ask,
        trigger="job",
        toolset="chat",
        owner="synthetic-reader",
        now=now,
    )

    async def in_scope(_tool: str, _args: JsonObject, _context: ToolContext) -> None:
        return None

    providers = Providers(hubspot.provider())
    try:
        context = ToolContext(
            session,
            MemoryStore(),
            database,
            providers=providers,
            task=task,
            clock=clock,
            authorize=in_scope,
            review_required=True,
        )
        entered = {"app": "hubspot", "connection": selected.id}
        await _complete_reads(context, selected, reads)
        proposal = {**entered, "action": _CREATE, "arguments": {"body": _CONTACT}}
        original = deepcopy(proposal)
        requests = len(hubspot.requests)
        made = json.loads(
            await apps_api_call(proposal, replace(context, tool_call_id="add-contact"))
        )
        assert "approval_id" in made, made
        card = approvals.find_card(database, made["approval_id"])
        assert card is not None
        assert proposal == original
        assert len(hubspot.requests) == requests
        assert not hubspot.writes
        return card, original
    finally:
        await providers.aclose()
        tasks.finish(database, task, "completed", now=now)


async def _complete_reads(
    context: ToolContext, selected: connections.Connection, reads: Reads
) -> None:
    task = context.task
    assert task is not None
    database = context.database

    async def read(call_id: str, action: str, arguments: JsonObject) -> JsonObject:
        args = {
            "app": "hubspot",
            "connection": selected.id,
            "action": action,
            "arguments": arguments,
        }
        assert tasks.start_step(database, task, call_id, "RunAppAction", json.dumps(args))
        output = await apps_api_call(args, replace(context, tool_call_id=call_id))
        tasks.complete_step(database, task, call_id, output)
        result: JsonObject = json.loads(output)
        assert "error" not in result, result
        return result

    if reads in {"known", "partial"}:
        firm = await read(
            "read-company",
            _COMPANY,
            {"parameters": {"companyId": "210001", "properties": ["name"]}},
        )
        assert firm["response"]["properties"]["name"] == "Paper Kite"
        if reads == "known":
            pilot = await read(
                "read-deal",
                _DEAL,
                {
                    "body": {
                        "after": "0",
                        "filterGroups": [],
                        "limit": 5,
                        "properties": ["dealname"],
                        "sorts": [],
                    }
                },
            )
            assert pilot["response"]["results"][0]["properties"]["dealname"] == "Paper Kite pilot"
    elif reads != "missing":
        unrelated = {
            "id": "210001",
            "name": "Unrelated label",
            "properties": {"name": "Unrelated company", "dealname": "Unrelated deal"},
        }
        observed = {
            "source": {
                "provider": "attio" if reads == "other_provider" else "hubspot",
                "connection_id": "other-hubspot" if reads == "other_account" else selected.id,
                "account": "other@demo.example" if reads == "other_account" else selected.address,
                "action": _DEAL if reads == "other_type" else _COMPANY,
                "observed_at": context.clock().isoformat(),
            },
            "response": {"results": [unrelated]} if reads == "other_type" else unrelated,
        }
        assert tasks.start_step(database, task, "read-other", "RunAppAction", "{}")
        tasks.complete_step(database, task, "read-other", json.dumps(observed))


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("reads", "linked_to"),
    [
        ("known", "Paper Kite and Paper Kite pilot"),
        ("partial", "Paper Kite and 1 unnamed record"),
        ("missing", "2 unnamed records"),
        ("other_account", "2 unnamed records"),
        ("other_provider", "2 unnamed records"),
        ("other_type", "2 unnamed records"),
    ],
)
async def test_the_contact_card_uses_only_matching_hubspot_reads(
    fake_hubspot: FakeHubSpot, clock: MovableClock, reads: Reads, linked_to: str
) -> None:
    with closing(connect()) as database:
        card, proposal = await make_pending_contact(database, fake_hubspot, clock, reads)
        view = card_view(card)
        assert view.tool_action is not None
        assert [line.value for line in view.tool_action.lines if line.label == "Linked to"] == [
            linked_to
        ]
        assert view.heading == (
            "Allow Atlas to add Avery Quill (avery.quill@paper-kite.example) to HubSpot?"
        )
        assert [line.label for line in view.tool_action.lines] == [
            "First name",
            "Last name",
            "Email",
            "Job title",
            "Linked to",
        ]
        assert (view.status, view.yes_word, view.no_word) == ("pending", "Allow", "Deny")
        kept = approvals.find_card(database, card.id)
        assert kept is not None and kept.status == "pending"
        assert kept.payload["arguments"] == proposal
