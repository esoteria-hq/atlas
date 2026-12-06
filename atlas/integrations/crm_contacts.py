"""Native CRM contact fields retain observed identity and the connected user as owner."""

from collections.abc import Mapping
from typing import Any


def fields(provider: str, person: Mapping[str, str], rep: str) -> dict[str, Any]:
    name, email = person.get("name", "").strip(), person["email"]
    words = name.split()
    first = " ".join(words[:-1]) if len(words) > 1 else name
    last = words[-1] if len(words) > 1 else ""
    if provider == "hubspot":
        properties = {"email": email, "hubspot_owner_id": rep}
        for key, value in (
            ("firstname", first),
            ("lastname", last),
            ("jobtitle", person.get("title", "")),
            ("company", person.get("company", "")),
        ):
            if value:
                properties[key] = value
        return {"properties": properties}
    if provider == "salesforce":
        if not name:
            raise ValueError("A Salesforce Contact requires an observed name before creation.")
        return {
            "Email": email,
            "FirstName": first if last else "",
            "LastName": last or name,
            "OwnerId": rep,
            **({"Title": person["title"]} if person.get("title") else {}),
        }
    if provider == "pipedrive":
        return {
            "name": name or email,
            "owner_id": int(rep),
            "emails": [{"value": email, "primary": True, "label": "work"}],
        }
    raise ValueError("This CRM has no verified native contact creation adapter.")
