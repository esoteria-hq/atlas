"""Seed a verify-atlas run with a prospect list Atlas is filling, for Sales' Lists and the list
view: "RevOps heads, Series B", eight people found in Apollo, the sixth dropped by the user, five
work emails in, two rows researched; an approved Apollo email lookup on it under way (so Atlas is
filling `Work email` now) and a Clay research of it waiting on the user's yes. Beside it,
"Fintech CFOs", made earlier, with nothing filled yet. Demo people only, at the demo world's
companies and `.example` addresses.

Usage, from the repo root (in the Linux container, `infra/verify-linux/verify exec uv run python …`;
then `reload`):

    ATLAS_HOME=$PWD/.verify/<run>/home \
      uv run python .claude/skills/verify-atlas/seed-prospect-list.py
"""

import os
import sqlite3
import sys
import time
import uuid
from contextlib import closing
from pathlib import Path

from atlas.store import approvals, sessions
from atlas.store.db import connect
from atlas.store.prospects import Choice, Prospect, Research, choose, make_list

_HOME = os.environ.get("ATLAS_HOME", "").strip()
if not _HOME or Path(_HOME).expanduser().resolve() == (Path.home() / ".atlas").resolve():
    sys.exit("Set ATLAS_HOME to a run's profile (.verify/<run>/home); this never writes ~/.atlas.")

QUESTION = "Is the company hiring for sales?"

# Each person: name, title, company, place, work email ("" while Atlas hasn't found it), and what
# research answered about their company, if it has.
PEOPLE: list[tuple[str, str, str, str, str, str | None]] = [
    (
        "Sarah Chen",
        "Head of RevOps",
        "Wingtip",
        "Austin, US",
        "sarah@wingtip.example",
        "Yes, two SDR roles",
    ),
    (
        "Tom Okafor",
        "VP Revenue Operations",
        "Globex",
        "Lagos, NG",
        "tom@globex.example",
        "No open sales roles",
    ),
    ("Dana Ortiz", "RevOps Manager", "Contoso", "Denver, US", "dana@contoso.example", None),
    ("Priya Shah", "Director of RevOps", "Fabrikam", "London, GB", "priya@fabrikam.example", None),
    ("Lee Park", "Head of Sales Ops", "Northwind", "Seoul, KR", "lee@northwind.example", None),
    ("Ann Dropped", "RevOps Lead", "Initech", "Boston, US", "", None),
    ("Marta Ruiz", "RevOps Lead", "Tailspin", "Madrid, ES", "", None),
    ("Ken Ito", "Revenue Operations", "Litware", "Osaka, JP", "", None),
]


def spend(
    database: sqlite3.Connection, session_id: str, list_id: str, name: str, work: str, now: float
) -> str:
    app = "Apollo" if work == "apollo.emails" else "Clay"
    payload = {
        "app": app,
        "action": "Get work emails" if app == "Apollo" else f"Research each company: “{QUESTION}”",
        "work": work,
        "list_id": list_id,
        "prospect_list": name,
        "rows": [],
        "count": 3,
        "most": 3,
        "unit": "people" if app == "Apollo" else "companies",
        "credits_each": 1.0,
        "estimated_credits": 3.0,
        "balance": 120.0,
        "left_out": 0,
        **(
            {"question": QUESTION, "function_id": "t_research", "actions": None}
            if app == "Clay"
            else {}
        ),
    }
    card = approvals.create_card(
        database,
        session_id=session_id,
        tool_call_id=uuid.uuid4().hex,
        connection_id=None,
        account="",
        kind="credits.spend",
        payload=payload,
        summary=f"Get emails from Apollo for “{name}”"
        if app == "Apollo"
        else f"Research “{name}” in Clay",
        now=now,
    )
    return card.id


def main() -> None:
    now = time.time()
    with closing(connect()) as database:
        session_id = uuid.uuid4().hex
        sessions.create_session(database, session_id, source="chat", model="gpt", now=now - 7200)
        sessions.set_title(database, session_id, "RevOps heads at Series B companies", source="rep")
        made = make_list(
            database,
            name="RevOps heads, Series B",
            ask="RevOps heads at Series B companies",
            source="apollo",
            search={},
            people=[
                Prospect(name, title, company, place=place, email=email)
                for name, title, company, place, email, _ in PEOPLE
            ],
            research=[
                Research(QUESTION, answer, "Its careers page", "careers page") if answer else None
                for *_, answer in PEOPLE
            ],
            session_id=session_id,
            now=now - 3600,
        )
        list_id = made.list.id
        choose(database, list_id, Choice(names=("Ann Dropped",)), "drop")
        emails = spend(database, session_id, list_id, made.list.name, "apollo.emails", now)
        approvals.start_sending(
            database, emails, approvals.find_card(database, emails).payload, now=now, by="pressed"
        )
        waiting = spend(database, session_id, list_id, made.list.name, "clay.research", now)
        make_list(
            database,
            name="Fintech CFOs",
            ask="CFOs at fintech companies",
            source="apollo",
            search={},
            people=[Prospect("Ruth Okoro", "CFO", "Contoso"), Prospect("Sam Lee", "CFO", "Globex")],
            session_id=None,
            now=now - 86_400,
        )
    print(f"lists: {list_id} (filling Work email, card {emails}; waiting {waiting}), Fintech CFOs")


if __name__ == "__main__":
    main()
