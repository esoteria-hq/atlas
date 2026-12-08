"""`FindContacts`: people in the user's contacts, the people they've emailed and their company's
directory, in every connected account, and in the Contacts app on a Mac that has it switched on
(`mac_contacts.mac_people`)."""

import asyncio
import json
from typing import Any

import httpx

from atlas.connections import contacts
from atlas.connections.reach import (
    NotConnected,
    Reach,
    not_allowed,
    products_on_connecting,
    providers_doing,
)
from atlas.integrations.contact_types import Contact, PeopleFound
from atlas.integrations.errors import ProviderError
from atlas.store.connections import PROVIDER_NAMES
from atlas.tools import step_words
from atlas.tools.arguments import count, text
from atlas.tools.connected import reach_from, reachable_from
from atlas.tools.mac_contacts import mac_people
from atlas.tools.registry import Account, JsonObject, Step, ToolContext, register, tool_error


def _no_contacts() -> str:
    names = " or ".join(
        PROVIDER_NAMES[provider]
        for provider in providers_doing("contacts")
        if "contacts" in products_on_connecting(provider)
    )
    return f"No contacts are connected. Ask the user to connect {names} on the Connectors page."


async def contacts_find(args: JsonObject, context: ToolContext) -> str:
    query = text(args, "query")
    if query is None:
        return tool_error("query is required: a name, address or company.")
    try:
        account = text(args, "account")
        reaches = (
            [reach_from(context, account, "contacts")]
            if account
            else reachable_from(context, "contacts")
        )
    except NotConnected as error:
        return tool_error(str(error))
    if not reaches:
        return tool_error(_no_contacts())
    allowed = [reach for reach in reaches if reach.allows("contacts")]
    if not allowed:
        return tool_error(not_allowed(reaches, "contacts"))
    limit = count(args, "max_results", 10, at_most=30)
    searched, (on_mac, mac_problem) = await asyncio.gather(
        asyncio.gather(*(_search(reach, query, limit) for reach in allowed)),
        mac_people(context, query, limit),
    )
    found = [_listed(reach, contact) for reach, people in searched for contact in people.contacts]
    found += on_mac
    result: dict[str, Any] = {"contacts": found, "message": f"Found {len(found)} people."}
    problems = [f"{reach.account}: {p}" for reach, people in searched for p in people.problems]
    problems += [mac_problem] if mac_problem else []
    if problems:
        result["problems"] = problems
    return json.dumps(result, ensure_ascii=False)


async def _search(reach: Reach, query: str, limit: int) -> tuple[Reach, PeopleFound]:
    try:
        return reach, await contacts.search(reach, query, limit=limit)
    except ProviderError as error:
        return reach, PeopleFound([], [str(error)])
    except httpx.HTTPError:
        return reach, PeopleFound(
            [], [f"{PROVIDER_NAMES[reach.connection.provider]} didn't answer."]
        )


def _listed(reach: Reach, contact: Contact) -> JsonObject:
    return {
        "account": reach.account,
        "name": contact.name,
        "emails": contact.emails,
        "phones": contact.phones,
        "organization": contact.organization,
        "title": contact.title,
        "source": contact.source,
    }


_SCHEMA: JsonObject = {
    "description": (
        "Find people by name, address or company in the address books of the user's connected"
        " accounts, the people they've"
        " emailed (source emailed) and their company's directory. Returns each person with the"
        " account they came from, their addresses, phones, company, title and source. Not for"
        " what Atlas knows about a person (SearchRolodex)."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "Required: a name, an email address, a phone number or a company.",
            },
            "account": {"type": "string", "description": "Only this account's contacts."},
            "max_results": {"type": "integer", "description": "Per source; default 10."},
        },
        "required": ["query"],
    },
}

register(
    "FindContacts",
    _SCHEMA,
    contacts_find,
    needs=Account("contacts"),
    namespace="email",
    step=Step(("look", "up who that is"), about=step_words.looked_up("", "query")),
    status="people",
    row=("Find contacts", "reads"),
)
