"""Write seed-contacts.csv into a run's Rolodex as the pages a reading would have written: one per
person and one per company with its deals, a deal page for the Acme pilot and a topic page for the
SOC 2 reviews Sam and Marcus share, through the engine's own page writer, so the Rolodex, a
person's page, a company's, a deal's and a topic's and every card's worth show without the model.
Run by
`atlas-verify.mjs seed` with ATLAS_HOME set to the run's home."""

import csv
import datetime
import os
import sys
from pathlib import Path
from typing import Any

from atlas import config
from atlas.store import rolodex_log, rolodex_uploads
from atlas.store.rolodex_pages import Change, write
from atlas.store.rolodex_people import with_top_block

# Writes test data, so only into the profile ATLAS_HOME names: never the developer's own
# ~/.atlas, where atlas.paths falls back when ATLAS_HOME is unset (it once seeded 19 cards there).
_HOME = os.environ.get("ATLAS_HOME", "").strip()
if not _HOME or Path(_HOME).expanduser().resolve() == (Path.home() / ".atlas").resolve():
    sys.exit("Set ATLAS_HOME to a run's profile (.verify/<run>/home); this never writes ~/.atlas.")

CONTACTS = Path(__file__).with_name("seed-contacts.csv")
# The CSV's CRM words for each deal's stage, read as the Rolodex's own stages.
STAGES = {"Qualified": "contacted", "Proposal": "negotiating", "Negotiation": "negotiating"}
# Nina has no deal and no word on who she is, so she lands under Not sure yet.
RELATIONSHIP = {"Nina Patel": "unsure"}
# The Acme pilot has a story, so it gets a deal page; its stage and amount stay on Acme's entry,
# which links it back (docs/adr/2026-11-26-deals-and-topics-get-rolodex-pages.md).
PILOT = {
    "kind": "deal",
    "name": "Acme pilot",
    "company": "companies/acme",
    "deal": "Acme pilot",
    "people": ["people/priya-shah"],
}
PILOT_STORY = """
# Acme pilot

[[people/priya-shah]] asked for a 40-seat pilot for [[companies/acme]]'s operations team after the
October demo. The proposal went out at forty thousand dollars; she wants the security answers
first, which the [[topics/soc-2-reviews]] covers.

Uncertainties: who signs on Acme's side is not yet said.
"""
# Two buyers asking the same security questions: work several people share, so a topic page.
REVIEWS = {
    "kind": "topic",
    "name": "SOC 2 reviews",
    "people": ["people/sam-cole", "people/marcus-lee"],
    "companies": ["companies/acme", "companies/globex"],
}
REVIEWS_STORY = """
# SOC 2 reviews

[[people/sam-cole]] at Acme and [[people/marcus-lee]] at Globex each sent a security questionnaire.
Acme's answers hold up the [[deals/acme-pilot]].

Uncertainties: whether Globex needs the full report or the summary.
"""


def slug(name: str) -> str:
    return "-".join(name.lower().split())


def pages(rows: list[dict[str, str]], today: datetime.date) -> list[Change]:
    companies: dict[str, dict[str, Any]] = {}
    changes = []
    for row in rows:
        person, company = slug(row["Name"]), slug(row["Company"])
        held = companies.setdefault(
            company,
            {
                "kind": "company",
                "name": row["Company"],
                "domains": [row["Email"].split("@")[1]],
                "deals": [],
                "updated": today,
            },
        )
        if row["Deal"]:
            held["deals"].append(
                {
                    "name": row["Deal"],
                    "stage": STAGES[row["Stage"]],
                    "crm_stage": row["Stage"],
                    "amount": int(row["Amount"]),
                    "currency": row["Currency"],
                    "people": [f"people/{person}"],
                }
            )
        fields = {
            "kind": "person",
            "name": row["Name"],
            "handles": [row["Email"]],
            "company": f"companies/{company}",
            "title": row["Title"],
            "relationship": RELATIONSHIP.get(row["Name"], "prospect"),
            "updated": today,
        }
        body = f"\n# {row['Name']}\n\n{row['Title']} at [[companies/{company}]].\n"
        changes.append(Change(f"people/{person}.md", with_top_block(fields, body)))
    for deal in companies["acme"]["deals"]:
        if deal["name"] == PILOT["deal"]:
            deal["page"] = "deals/acme-pilot"
    for company, fields in companies.items():
        body = f"\n# {fields['name']}\n"
        changes.append(Change(f"companies/{company}.md", with_top_block(fields, body)))
    changes.append(
        Change("deals/acme-pilot.md", with_top_block(PILOT | {"updated": today}, PILOT_STORY))
    )
    changes.append(
        Change(
            "topics/soc-2-reviews.md", with_top_block(REVIEWS | {"updated": today}, REVIEWS_STORY)
        )
    )
    return changes


def main() -> None:
    with CONTACTS.open(newline="") as file:
        rows = list(csv.DictReader(file))
    changes = pages(rows, datetime.date.today())
    write(changes, by="atlas", why="read seed-contacts.csv", from_code=True)
    folders = [change.path.split("/")[0] for change in changes]
    print(
        f"rolodex: {folders.count('people')} people, {folders.count('companies')} companies,"
        f" {folders.count('deals')} deal page, {folders.count('topics')} topic page"
    )
    # The file is kept as a drop on Connectors keeps it, and log.md says it was read, as the reading
    # that wrote these pages logs it (`upload | <id> read`): the file is not left waiting for a
    # reading, which needs the model, so a keyless run asks no model on arrival (FIX-SPEC-R5 R72).
    now = datetime.datetime.now(config.rep_timezone() or datetime.UTC)
    kept = rolodex_uploads.save(
        CONTACTS.name,
        CONTACTS.read_text(encoding="utf-8"),
        kind="csv",
        continues=False,
        now=now.timestamp(),
    )
    rolodex_log.add("upload", f"{kept.id} read", at=now.strftime("%Y-%m-%d %H:%M"))
    print(f"contacts: {rolodex_uploads.rows(kept)} rows kept, read")


if __name__ == "__main__":
    main()
