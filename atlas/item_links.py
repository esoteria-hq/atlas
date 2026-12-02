"""Where an item opens in the rep's own app, built one way for every card that links to it (an
approved card's result and an Atlas card's about line): a Gmail message or thread, and a CRM
record. A leaf the store, connections and approvals share."""

from urllib.parse import quote

# A record's kind as each CRM's web address spells it, by the CRM's word for one record or its
# object's name (HubSpot's "deal" or "deals").
_HUBSPOT = {
    **dict.fromkeys(("deal", "deals"), "deal"),
    **dict.fromkeys(("contact", "contacts", "person"), "contact"),
    **dict.fromkeys(("company", "companies"), "company"),
}
_SALESFORCE = {
    **dict.fromkeys(("account", "company"), "Account"),
    **dict.fromkeys(("contact", "person"), "Contact"),
    "lead": "Lead",
    **dict.fromkeys(("opportunity", "deal"), "Opportunity"),
}
_PIPEDRIVE = {
    **dict.fromkeys(("deal", "deals"), "deal"),
    **dict.fromkeys(("person", "persons"), "person"),
    **dict.fromkeys(("organization", "organizations", "company"), "organization"),
}


def gmail(account: str | None, item_id: str) -> str:
    """A Gmail message or thread in the rep's mailbox `account`: Gmail's web app opens a thread by
    its own id or any of its messages'."""
    signed_in = f"?authuser={quote(account)}" if account else ""
    return f"https://mail.google.com/mail/{signed_in}#all/{quote(item_id, safe='')}"


def crm_record(provider: str, where: str | None, kind: str, record_id: str) -> str | None:
    """A CRM record at its CRM: HubSpot's under its hub (`where` its hub id), Salesforce's and
    Pipedrive's at the account's own address (`where`). `kind` is the CRM's word for one record or
    its object's name ("lead", "Opportunity", "persons"); None for another CRM or kind."""
    if not where or not record_id:
        return None
    key, record = kind.lower(), quote(record_id, safe="")
    match provider:
        case "hubspot" if key in _HUBSPOT:
            return f"https://app.hubspot.com/contacts/{quote(where)}/{_HUBSPOT[key]}/{record}"
        case "salesforce" if key in _SALESFORCE:
            return f"{where.rstrip('/')}/lightning/r/{_SALESFORCE[key]}/{record}/view"
        case "pipedrive" if key in _PIPEDRIVE:
            return f"{where.rstrip('/')}/{_PIPEDRIVE[key]}/{record}"
        case _:
            return None
