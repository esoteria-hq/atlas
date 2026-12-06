"""Seed a verify-atlas run with three open deals at three stages for Sales' Deals table: Fieldline's
Rollout (meeting, closing in 18 days, its two people last in touch 2 and 6 days ago), Keel's Trial
(replied, in euros, no close date, quiet 20 days) and Harbor's Renewal (negotiating, closing in 5
days, in touch yesterday). The pages go through the engine's own page writer, beside
seed-rolodex.py's, whose deals have no close date and no one in touch.

Usage, from the repo root (in the Linux container, `infra/verify-linux/verify exec uv run python …`;
then `reload`):

    ATLAS_HOME=$PWD/.verify/<run>/home \
      uv run python .claude/skills/verify-atlas/seed-deal-stages.py
"""

import datetime
import os
import sys
from pathlib import Path
from typing import Any

from atlas.store.rolodex_pages import Change, write
from atlas.store.rolodex_people import with_top_block

_HOME = os.environ.get("ATLAS_HOME", "").strip()
if not _HOME or Path(_HOME).expanduser().resolve() == (Path.home() / ".atlas").resolve():
    sys.exit("Set ATLAS_HOME to a run's profile (.verify/<run>/home); this never writes ~/.atlas.")

# Each company: its deal (name, stage, amount, currency, days to close or None) and its people
# (name, title, days since last in touch).
DEALS: dict[str, tuple[tuple[str, str, int, str, int | None], list[tuple[str, str, int]]]] = {
    "Fieldline": (
        ("Rollout", "meeting", 52000, "USD", 18),
        [("Ana Ruiz", "Head of Revenue", 6), ("Ben Ode", "RevOps lead", 2)],
    ),
    "Keel": (("Trial", "replied", 8000, "EUR", None), [("Dan Keel", "Founder", 20)]),
    "Harbor": (("Renewal", "negotiating", 30000, "USD", 5), [("Cara Lin", "CFO", 1)]),
}


def slug(name: str) -> str:
    return "-".join(name.lower().split())


def pages(today: datetime.date) -> list[Change]:
    changes: list[Change] = []
    for company, ((deal, stage, amount, currency, closes), people) in DEALS.items():
        entry: dict[str, Any] = {
            "name": deal,
            "stage": stage,
            "amount": amount,
            "currency": currency,
            "people": [f"people/{slug(name)}" for name, _, _ in people],
        }
        if closes is not None:
            entry["close"] = (today + datetime.timedelta(days=closes)).isoformat()
        fields = {
            "kind": "company",
            "name": company,
            "domains": [f"{slug(company)}.example"],
            "deals": [entry],
            "updated": today,
        }
        changes.append(
            Change(f"companies/{slug(company)}.md", with_top_block(fields, f"\n# {company}\n"))
        )
        for name, title, quiet in people:
            person = {
                "kind": "person",
                "name": name,
                "handles": [f"{name.split()[0].lower()}@{slug(company)}.example"],
                "company": f"companies/{slug(company)}",
                "title": title,
                "relationship": "prospect",
                "last_touch": (today - datetime.timedelta(days=quiet)).isoformat(),
                "updated": today,
            }
            body = f"\n# {name}\n\n{title} at [[companies/{slug(company)}]].\n"
            changes.append(Change(f"people/{slug(name)}.md", with_top_block(person, body)))
    return changes


def main() -> None:
    changes = pages(datetime.date.today())
    write(changes, by="atlas", why="seed deal stages", from_code=True)
    print(f"deals: {', '.join(deal[0] for deal, _ in DEALS.values())} ({len(changes)} pages)")


if __name__ == "__main__":
    main()
