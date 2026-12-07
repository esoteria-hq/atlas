"""Seed a verify-atlas run with the work Atlas's sales routine suggestions look for, so Routines'
"Suggested by Atlas" shows Overnight prospecting, Account news, Manager 1:1 prep and Companies to
contact this week without a model: Rolodex pages for a company with an open deal (Contoso), a client
(Fabrikam), a prospect (Globex) and a partner (Initech, counted by none of them), a colleague (Sam
Lee), and a one-on-one with him tomorrow on the connected Google calendar. The pages go through the
engine's own page writer, added to those `seed` wrote when it ran first, the meeting through the
store's, as the calendar's read saves it.

Usage, from the repo root, after `$V fixture connect` (Google must be connected; then `$V reload`):

    ATLAS_HOME=$PWD/.verify/<run>/home \
      uv run python .claude/skills/verify-atlas/seed-sales-suggestions.py

It prints each suggestion's evidence, as `routine.suggestions` gives it.
"""

import datetime
import os
import sys
import time
from contextlib import closing
from pathlib import Path
from typing import Any

from seeded_pages import added  # beside this file, on the script's path

from atlas.store import meetings, routine_suggestions
from atlas.store.connections import list_connections
from atlas.store.db import connect
from atlas.store.rolodex_pages import Change, write

# Writes test data, so only into the profile ATLAS_HOME names: never the developer's own
# ~/.atlas, where atlas.paths falls back when ATLAS_HOME is unset (it once seeded 19 cards there).
_HOME = os.environ.get("ATLAS_HOME", "").strip()
if not _HOME or Path(_HOME).expanduser().resolve() == (Path.home() / ".atlas").resolve():
    sys.exit("Set ATLAS_HOME to a run's profile (.verify/<run>/home); this never writes ~/.atlas.")


def page(path: str, fields: dict[str, Any]) -> Change:
    return added(path, fields, f"\n# {fields['name']}\n")


def company(name: str, domain: str, today: datetime.date, **fields: Any) -> Change:
    slug = name.lower()
    top = {"kind": "company", "name": name, "domains": [domain], "updated": today, **fields}
    return page(f"companies/{slug}.md", top)


def main() -> None:
    today = datetime.date.today()
    with closing(connect()) as database:
        google = next(
            (
                c
                for c in list_connections(database)
                if c.provider == "google" and c.state == "connected"
            ),
            None,
        )
        if google is None:
            sys.exit("Connect Google first (`$V fixture connect`): the 1:1 goes on its calendar.")
        deal = {"name": "Contoso renewal", "stage": "negotiating", "people": []}
        write(
            [
                company("Contoso", "contoso.com", today, deals=[deal]),
                company("Fabrikam", "fabrikam.com", today, relationship="client"),
                company("Globex", "globex.com", today, relationship="prospect"),
                company("Initech", "initech.com", today, relationship="partner"),
                page(
                    "people/sam-lee.md",
                    {
                        "kind": "person",
                        "name": "Sam Lee",
                        "handles": ["sam.lee@northwind.io"],
                        "colleague": True,
                        "updated": today,
                    },
                ),
            ],
            by="atlas",
            why="seed-sales-suggestions.py",
            from_code=True,
        )
        start = datetime.datetime.now(datetime.UTC).replace(microsecond=0) + datetime.timedelta(
            days=1
        )
        meetings.save_meeting(
            database,
            {
                "title": "Weekly 1:1",
                "start": start.isoformat(),
                "end": (start + datetime.timedelta(minutes=30)).isoformat(),
                "attendees": [google.address, "sam.lee@northwind.io"],
                "all_day": False,
                "declined": False,
            },
            connection_id=google.id,
            calendar_id="primary",
            event_id="seed-sales-one-on-one",
        )
        for found in routine_suggestions.suggestions(database, now=time.time()):
            print(f"{found.template.name}: {found.evidence}")


if __name__ == "__main__":
    main()
