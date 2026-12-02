"""Write one full person page (Dana Whitfield) and her company's page (Northbeam) into a run's
Rolodex, each with several sections, through the engine's own page writer, so the overview a live
model writes for a page with real words (At a glance and each section's preview) can be read.
Run with ATLAS_HOME set to the run's home, after `$V seed` or on its own; then `$V reload`."""

import datetime
import os
import sys
from pathlib import Path

from atlas.store.rolodex_pages import Change, write
from atlas.store.rolodex_people import with_top_block

_HOME = os.environ.get("ATLAS_HOME", "").strip()
if not _HOME or Path(_HOME).expanduser().resolve() == (Path.home() / ".atlas").resolve():
    sys.exit("Set ATLAS_HOME to a run's profile (.verify/<run>/home); this never writes ~/.atlas.")

DANA = """
# Dana Whitfield

## About them

Dana runs revenue operations at [[companies/northbeam]] and owns the tooling budget. You met her
at SaaStr in September through Omar Haddad, who used to work with her at Fennick.

## Role at Northbeam

VP Revenue Operations since March 2026, reporting to the CRO, Leo Marsh. She signs anything under
$50,000 herself; above that Leo signs. She replaced Northbeam's old forecasting spreadsheet with
Clari last year and is wary of another rollout before Q1.

## The relationship

Two calls so far. On 4 November she asked for a pilot limited to the EMEA team (12 seats). On
18 November she said legal needs the data processing agreement before anything is signed.

## Open threads

- You owe her the DPA and the security questionnaire, promised for 28 November.
- She owes you the name of the EMEA team lead who will run the pilot.

## You said

**You said** (19 Nov): She prefers a short email over a call, and never before 10am Pacific.
"""

NORTHBEAM = """
# Northbeam

## About the company

Logistics software for mid-size freight brokers, about 400 people, headquartered in Denver with
an EMEA office in Rotterdam. Series C in June 2026 ($60M, led by Insight).

## Deals

The Northbeam EMEA pilot: 12 seats at $1,500 a seat, $18,000 a year, in negotiation since
4 November. Close hoped for 15 December, waiting on legal's review of the DPA.

## People

[[people/dana-whitfield]] (VP Revenue Operations) is the buyer. Leo Marsh, the CRO, signs above
$50,000 and hasn't been in touch.

## Open threads

- Legal needs the DPA before signing; you promised it for 28 November.
- They use Clari for forecasting and want to know how Atlas sits beside it.
"""


def main() -> None:
    today = datetime.date.today()
    dana = {
        "kind": "person",
        "name": "Dana Whitfield",
        "handles": ["dana@northbeam.io"],
        "company": "companies/northbeam",
        "title": "VP Revenue Operations",
        "relationship": "prospect",
        "updated": today,
    }
    northbeam = {
        "kind": "company",
        "name": "Northbeam",
        "domains": ["northbeam.io"],
        "deals": [
            {
                "name": "Northbeam EMEA pilot",
                "stage": "negotiating",
                "crm_stage": "Negotiation",
                "amount": 18000,
                "currency": "USD",
                "people": ["people/dana-whitfield"],
            }
        ],
        "updated": today,
    }
    write(
        [
            Change("people/dana-whitfield.md", with_top_block(dana, DANA)),
            Change("companies/northbeam.md", with_top_block(northbeam, NORTHBEAM)),
        ],
        by="atlas",
        why="seed a full person page and its company's",
        from_code=True,
    )
    print("rolodex: Dana Whitfield and Northbeam, full pages")


if __name__ == "__main__":
    main()
