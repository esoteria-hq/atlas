"""Observed campaign participants remain distinct people, with the name, title and company their
Rolodex page holds when they have one."""

import sqlite3
from email.utils import getaddresses
from typing import Any

from atlas.campaign_types import Campaign
from atlas.store import rolodex_pages
from atlas.store.prospects import list_rows
from atlas.store.rolodex_people import page_for_address, rep_addresses
from atlas.store.rolodex_rules import is_address
from atlas.text_security import redact


def participants(
    database: sqlite3.Connection, campaign: Campaign, event: dict[str, Any]
) -> tuple[dict[str, dict[str, str]], list[str]]:
    email = str(event["email"]).casefold()
    fields = {"email": email, "name": "", "company": "", "title": ""}
    if campaign.plan.prospect_list_id:
        rows = [
            row
            for row in list_rows(database, campaign.plan.prospect_list_id, limit=10000).rows
            if row.prospect.email.casefold() == email
        ]
        if len(rows) == 1:
            fields.update(
                name=rows[0].prospect.name,
                company=rows[0].prospect.company,
                title=rows[0].prospect.title,
            )
    found = {email: fields} if is_address(email) else {}
    gaps: list[str] = []
    if event["kind"] == "reply":
        addresses = getaddresses([str(event["evidence"].get("from", ""))])
        if len(addresses) != 1 or not is_address(addresses[0][1]):
            gaps.append(
                event["id"] + ": actual reply sender is unresolved; no sender contact created."
            )
        else:
            name, sender = addresses[0]
            found.setdefault(
                sender.casefold(),
                {"email": sender.casefold(), "name": name, "title": "", "company": ""},
            )
    rep = rep_addresses(database) | {
        account.casefold() for account in campaign.plan.sender_accounts
    }
    found = {address: values for address, values in found.items() if address not in rep}
    for address, values in found.items():
        # Who someone is comes from their page; the nightly reading makes pages, never a check.
        page = page_for_address(address)
        if page is None:
            continue
        company = page.top.get("company")
        held = {
            "name": page.name,
            "title": page.top.get("title"),
            "company": _company_name(company) if isinstance(company, str) else None,
        }
        values.update({field: value for field, value in held.items() if isinstance(value, str)})
    for values in found.values():
        if any(redact(value) != value for value in values.values()):
            raise ValueError("Keep credentials out of CRM contact fields.")
    return found, gaps


def _company_name(company: str) -> str | None:
    page = rolodex_pages.indexed(company + ".md")
    return page.name if page else None
