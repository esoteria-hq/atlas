"""Rolodex pages for the API's tests: any page as a reading writes it, and Priya at Acme on Acme's
open $40,000 pilot, read from HubSpot, with Sam at Globex on no deal, which the tests of a card's
worth share."""

from datetime import UTC, datetime
from typing import Any

import yaml

from atlas.store.rolodex_pages import Change, read, write

# The pilot's key, as a card's worth names its deal.
PILOT = "companies/acme.md#Acme pilot"
NOTE = "raw/2026/10/hs-18273645.md"


def page(path: str, body: str = "", **fields: Any) -> None:
    """Write a page whose top block is `fields` and `body` below its heading, as a reading would,
    over any page there."""
    fields = {"kind": "person" if path.startswith("people/") else "company", **fields}
    top = yaml.safe_dump({**fields, "updated": "2026-10-23"}, sort_keys=False)
    now = read(path)
    text = (
        f"---\n{top}---\n\n# {fields['name']}\n"
        + (f"\n{body}\n" if body else "")
        + "\nUncertainties: none.\n"
    )
    if now is None or now.text != text:
        write([Change(path, text, now.version if now else None)], by="atlas", why="reading")


def write_pilot(*, currency: str = "USD", body: str = "") -> str:
    """Priya, Sam, Acme with its pilot (in `currency`) and `body` in its page's words, and the
    HubSpot note it was read from; the pilot's key."""
    if read(NOTE) is None:
        write([Change(NOTE, "# HubSpot deal 18273645\n")], by="atlas", why="reading")
    page("people/priya-shah.md", name="Priya Shah", handles=["priya@acme.com"])
    page("people/sam-lee.md", name="Sam Lee", handles=["sam@globex.com"])
    pilot = {
        "name": "Acme pilot",
        "stage": "meeting",
        "crm_stage": "Proposal",
        "amount": 40_000,
        "currency": currency,
        "people": ["people/priya-shah"],
        "source": NOTE,
    }
    page("companies/acme.md", body, name="Acme", deals=[pilot])
    return PILOT


def pilot_how() -> str:
    """How the pilot's worth was worked out: read from its note on the day it was written."""
    today = datetime.now(UTC)
    return (
        "Acme's open deal, $40,000 at Proposal, read from HubSpot deal 18273645 on"
        f" {today.day} {today:%b}"
    )
