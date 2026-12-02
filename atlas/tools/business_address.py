"""`SaveBusinessAddress` (chat and a routine's run): keeps the company name and business postal
address the user gave when Atlas asked for them, on the first quote for a campaign Atlas runs
(`atlas.business_address`), or gave later to change them; chat is the only place they are set.
Every email of such a campaign ends with them and the reply-stop line. Offered where Atlas's own
lookups are switched on, as `ProposeSalesQuote` is."""

import json

from atlas.business_address import footer, save_business_address
from atlas.integrations.blitz import lookups_configured
from atlas.tools.registry import Effects, JsonObject, ToolContext, register, tool_error


def business_address_save(args: JsonObject, _context: ToolContext) -> str:
    company, address = args.get("company"), args.get("address")
    if not isinstance(company, str) or not isinstance(address, str):
        return tool_error("Give the user's company name and business postal address, as they said.")
    try:
        kept = save_business_address(company, address)
    except ValueError as refused:
        return tool_error(str(refused))
    shown = footer(kept).replace("\n", " / ")
    return json.dumps(
        {
            "company": kept.company,
            "address": kept.address,
            "message": f"Saved the user's business address: every email of a campaign Atlas runs"
            f" ends with “{shown}”. The user changes it by giving you a new one in chat.",
        },
        ensure_ascii=False,
    )


_SCHEMA: JsonObject = {
    "description": (
        "Save the user's company name and business postal address, as they gave them when you"
        " asked for them for a campaign quote, or when they give new ones to change them. Every"
        " email of a campaign Atlas runs ends with them; then propose any waiting quote again."
        " Not for the user's home or shipping address (the Vault's SaveVaultEntry). Returns the"
        " saved company and address and the footer every campaign email now ends with."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "company": {"type": "string", "description": "The company's name, as the user said."},
            "address": {"type": "string", "description": "Its postal address, as the user said."},
        },
        "required": ["company", "address"],
    },
}

register(
    "SaveBusinessAddress",
    _SCHEMA,
    business_address_save,
    check_fn=lookups_configured,
    namespace="atlas",
    step=("save", "your business address"),
    effects=Effects(acts=True),
)
