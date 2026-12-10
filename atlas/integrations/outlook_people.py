"""Microsoft's people for the user (Graph /me/people): contacts, people they work or write with,
and their company's directory, by relevance."""

from typing import Any

import httpx

from atlas.integrations.contact_types import Contact
from atlas.integrations.errors import provider_error
from atlas.integrations.microsoft import GRAPH

type Json = dict[str, Any]


_FIELDS = "displayName,scoredEmailAddresses,phones,companyName,jobTitle,personType"


async def search(
    http: httpx.AsyncClient, access_token: str, query: str, *, limit: int
) -> list[Contact]:
    response = await http.get(
        f"{GRAPH}/me/people",
        params={"$search": f'"{query}"', "$top": limit, "$select": _FIELDS},
        headers={"Authorization": f"Bearer {access_token}"},
    )
    if response.is_error:
        raise provider_error("Microsoft", response)
    return [_contact(person) for person in response.json().get("value", [])]


def _contact(person: Json) -> Contact:
    kind: Json = person.get("personType", {})
    subclass = str(kind.get("subclass", ""))
    source = (
        "contacts"
        if subclass == "PersonalContact"
        else "directory"
        if subclass == "OrganizationUser"
        else "emailed"
    )
    return Contact(
        name=str(person.get("displayName", "")),
        emails=[
            str(e["address"]) for e in person.get("scoredEmailAddresses", []) if e.get("address")
        ],
        phones=[str(p["number"]) for p in person.get("phones", []) if p.get("number")],
        organization=str(person.get("companyName") or ""),
        title=str(person.get("jobTitle") or ""),
        source=source,
    )
