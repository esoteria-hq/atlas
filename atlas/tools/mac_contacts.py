"""`FindMacContacts`: people in the user's Mac's own Contacts, read on the Mac at the moment
Atlas asks (`contacts.find` over the device line), as Grok Bot's FindContacts reads them. Each
number comes in international form where the Mac could make one, so Atlas can text it.
`contacts_find` adds the same people to its accounts' (`mac_people`)."""

import json
from typing import Any

from atlas import phone_numbers
from atlas.devices.devices import Devices, NotAnswered, Refused
from atlas.tools.arguments import count, text
from atlas.tools.on_the_mac import ask_mac
from atlas.tools.registry import JsonObject, OnTheMac, ToolContext, register, tool_error

_WITHIN_S = 20


async def mac_contacts_find(args: JsonObject, context: ToolContext) -> str:
    query = text(args, "query")
    if query is None:
        return tool_error("query is required: a name, number or email.")
    params = {"query": query, "limit": count(args, "max_results", 10, at_most=50)}
    answered = await ask_mac(
        context, "mac_contacts", "contacts.find", params, within_s=_WITHIN_S, changes=False
    )
    if isinstance(answered, str):
        return answered
    contacts = [listed(contact) for contact in answered.result["contacts"]]
    message = f"Found {len(contacts)} of {answered.result['total']} people in Contacts."
    result: dict[str, Any] = {"mac": answered.device_name, "contacts": contacts, "message": message}
    return json.dumps(result, ensure_ascii=False)


async def mac_people(context: ToolContext, query: str, limit: int) -> tuple[list[JsonObject], str]:
    """The people in Contacts on the Mac that has it switched on, for `contacts_find`, and why
    there are none when it couldn't say (empty when no Mac has Contacts on)."""
    devices = context.devices
    if not isinstance(devices, Devices) or not devices.switched_on("mac_contacts"):
        return [], ""
    try:
        answered = await devices.ask(
            "mac_contacts",
            "contacts.find",
            {"query": query, "limit": limit},
            within_s=_WITHIN_S,
            stopped=context.stopped,
            changes=False,
        )
    except Refused as refused:
        return [], f"Contacts on {refused.device_name}: {refused.message}"
    except NotAnswered as error:
        return [], f"Contacts on the Mac: {error}"
    return [listed(contact) for contact in answered.result["contacts"]], ""


def listed(contact: JsonObject) -> JsonObject:
    """A Mac contact as contacts_find lists people: each number international where it could be,
    one written without its country read in the user's region (`phone_numbers`), never the Mac's,
    which an older desktop sent as `e164` and is not read."""
    region = phone_numbers.user_region()
    return {
        "name": contact["name"],
        "organization": contact.get("organization") or "",
        "phones": [
            phone_numbers.international(phone["number"], region) or phone["number"]
            for phone in contact["phones"]
        ],
        "emails": contact["emails"],
        "source": "mac",
    }


_SCHEMA: JsonObject = {
    "description": (
        "Find people in the Contacts app on the user's Mac by name, phone number or email:"
        " their numbers (in international form where it could be made, ready for"
        " SendIMessage), emails and company. Returns matching Mac contacts. Use FindContacts "
        "instead to search the user's"
        " connected accounts."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "A name, number or email."},
            "max_results": {"type": "integer", "description": "Default 10, at most 50."},
        },
        "required": ["query"],
    },
}

register(
    "FindMacContacts",
    _SCHEMA,
    mac_contacts_find,
    needs=OnTheMac("mac_contacts"),
    namespace="mac",
    step=("find", "contacts on your Mac"),
)
