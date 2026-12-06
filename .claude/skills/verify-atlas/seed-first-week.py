"""Seed a verify-atlas run as a profile in its first week, with only mail and a calendar, so
Routines' suggestions show what such a profile earns without a model: Rolodex pages, as a reading
of the mail would write them, for three people no one labelled yet who wrote last and wait on the
user (Noor Haddad at Lumen Labs 4 days, Theo Brandt 2, Ines Duarte, marked unsure, 1), a colleague
who waits too (Sam Lee, never counted), a client last in touch 35 days ago (Elena Ruiz at Contoso)
and two guests of the fixture's own meetings (Priya Shah at Acme, Marcus Webb at Globex); and two
more outside meetings, 5 and 6 days ahead, on the fixture's Google calendar beside its four 2 and 3
days ahead. No deal and no label beyond Elena's.

Usage, from the repo root, on `up --fixture productivity` after `fixture connect` (Google must
be connected; then `reload`). In the Linux container:

    infra/verify-linux/verify exec uv run python .claude/skills/verify-atlas/seed-first-week.py

It prints each suggestion's evidence as the store finds it now, before the page's read lists the
calendar's coming week.
"""

import datetime
import json
import os
import sys
import time
import urllib.request
from contextlib import closing
from pathlib import Path
from typing import Any

from seeded_pages import added  # beside this file, on the script's path

from atlas.store import routine_suggestions
from atlas.store.db import connect
from atlas.store.rolodex_pages import Change, write

# Writes test data, so only into the profile ATLAS_HOME names: never the developer's own
# ~/.atlas, where atlas.paths falls back when ATLAS_HOME is unset.
_HOME = os.environ.get("ATLAS_HOME", "").strip()
if not _HOME or Path(_HOME).expanduser().resolve() == (Path.home() / ".atlas").resolve():
    sys.exit("Set ATLAS_HOME to a run's profile (.verify/<run>/home); this never writes ~/.atlas.")

# Meetings the fixture's calendar lacks: days ahead, title and the one guest.
_MEETINGS = (
    (5, "Lumen Labs intro", "noor@lumen.example"),
    (6, "Harbor demo", "theo@harbor.example"),
)


def page(path: str, fields: dict[str, Any]) -> Change:
    return added(path, fields, f"\n# {fields['name']}\n")


def person(name: str, address: str, touched: int, **fields: Any) -> Change:
    slug = name.lower().replace(" ", "-")
    last = datetime.date.today() - datetime.timedelta(days=touched)
    top = {"kind": "person", "name": name, "handles": [address], "last_touch": last, **fields}
    return page(f"people/{slug}.md", top)


def company(name: str, domain: str) -> Change:
    slug = name.lower().replace(" ", "-")
    return page(f"companies/{slug}.md", {"kind": "company", "name": name, "domains": [domain]})


def on_the_calendar(days: int, title: str, guest: str) -> str:
    """A meeting `days` ahead on the fixture's Google calendar, through its own scenario."""
    port = json.loads((Path(_HOME).parent / "state.json").read_text())["enginePort"]
    body = {"scenario": "meeting-today", "title": title, "with": guest, "minutes": days * 1440}
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/verification/scenario",
        data=json.dumps(body).encode(),
        headers={"Authorization": "Bearer dev", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request) as answer:
        return json.loads(answer.read())["calendar"]


def main() -> None:
    write(
        [
            company("Lumen Labs", "lumen.example"),
            company("Contoso", "contoso.com"),
            company("Acme", "acme.com"),
            company("Globex", "globex.com"),
            person("Noor Haddad", "noor@lumen.example", 4, company="companies/lumen-labs",
                   waiting_on_user=True),
            person("Theo Brandt", "theo@harbor.example", 2, waiting_on_user=True),
            person("Ines Duarte", "ines@duarte.example", 1, relationship="unsure",
                   waiting_on_user=True),
            person("Sam Lee", "sam.lee@northwind.io", 3, colleague=True, waiting_on_user=True),
            person("Elena Ruiz", "elena@contoso.com", 35, company="companies/contoso",
                   relationship="client"),
            person("Priya Shah", "priya@acme.com", 6, company="companies/acme"),
            person("Marcus Webb", "marcus@globex.com", 8, company="companies/globex"),
        ],
        by="atlas",
        why="seed-first-week.py",
        from_code=True,
    )  # fmt: skip
    for days, title, guest in _MEETINGS:
        print(f"calendar: {on_the_calendar(days, title, guest)}")
    with closing(connect()) as database:
        for found in routine_suggestions.suggestions(database, now=time.time()):
            print(f"{found.template.name}: {found.evidence}")


if __name__ == "__main__":
    main()
