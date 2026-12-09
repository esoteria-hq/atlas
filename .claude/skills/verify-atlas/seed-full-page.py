"""A person's Rolodex page with everything its layout shows, through the engine's own
writer: Arjun Kapoor, a partner who wrote last and waits on the user, owing one thing, tied to six
pages, with an overview and seven sections; and three long suggestions kept for the page under the
key the engine reads them by, as if Atlas had suggested them, so its Say line shows them without a
model. Run after `$V seed` with ATLAS_HOME set to the run's home (`verify exec` in the container),
then `$V reload`."""

import datetime
import os
import re
import sys
from contextlib import closing
from datetime import UTC
from datetime import datetime as moment
from pathlib import Path

import yaml

from atlas import config
from atlas.api.contracts.page_suggestions import PageSubject, SuggestedPage
from atlas.api.page_grounds import ground_of
from atlas.api.page_suggestions import (
    _key,  # pyright: ignore[reportPrivateUsage] - the engine's own key, so the page reads what is kept
)
from atlas.store import db, page_suggestions
from atlas.store import rolodex_pages as pages
from atlas.store.page_suggestions import Suggestion
from atlas.store.rolodex_overview import fingerprint
from atlas.store.rolodex_page_checks import words_of
from atlas.store.rolodex_pages import Change, write
from atlas.store.rolodex_top_block import split_page

_HOME = os.environ.get("ATLAS_HOME", "").strip()
if not _HOME or Path(_HOME).expanduser().resolve() == (Path.home() / ".atlas").resolve():
    sys.exit("Set ATLAS_HOME to a run's profile; this never writes ~/.atlas.")

TODAY = datetime.date.today()
PATH = "people/arjun-kapoor.md"
NAME = "Arjun Kapoor"
NOTE = "raw/2026/11/nda-revised.md"
TIES = ["priya-shah", "dana-kim", "raj-mehta", "sam-lee", "lena-park", "tom-reyes"]
ASKS = [
    Suggestion(
        "search",
        "Find Arjun's revised NDA of 24 June",
        "Find Arjun's revised NDA of 24 June.",
    ),
    Suggestion(
        "doc",
        "Brief me on the tightened BaseThesis NDA",
        "Brief me on the tightened BaseThesis NDA.",
    ),
    Suggestion(
        "mail",
        "Draft answers to Arjun's comments",
        "Draft answers to Arjun's comments on the NDA.",
    ),
]


def day(n: int) -> str:
    return (TODAY + datetime.timedelta(days=n)).isoformat()


top: dict[str, object] = {
    "kind": "person",
    "name": NAME,
    "handles": ["arjun@basethesis.example"],
    "title": "Co-Founder and Director",
    "relationship": "partner",
    "last_touch": day(-6),
    "waiting_on_user": True,
    "owes": [
        {"who": "user", "what": "review and sign the tightened NDA of 24 June", "source": NOTE}
    ],
    "updated": TODAY.isoformat(),
}
words = f"""
# {NAME}

## About them

Arjun is Co-Founder and Director of BaseThesis Labs, the company you do research for as an
independent contractor: he signs the research agreement for the company, and his address is the
company's notice address under it ([note](../{NOTE})).

## The research agreement

The non-disclosure and research agreement is dated 5 May 2026 and covers synthetic reinforcement
learning environments. It engages you as an independent contractor; Arjun signs it for the company.

## The tightened NDA

On 24 June Arjun sent a revised NDA with a shorter notice period and a wider definition of
confidential information. He asked for your comments before he signs.

## Who he works with

He works with {", ".join(f"[[people/{slug}]]" for slug in TIES)}.

## Touches

- {day(-6)} · email · Arjun sent the revised NDA.
- {day(-20)} · meeting · Research scoping call.

## Notes

Prefers email to calls; answers within a day.

Uncertainties: none.
"""


def text_of(top: dict[str, object]) -> str:
    return f"---\n{yaml.safe_dump(top, sort_keys=False)}---\n{words}"


top["overview"] = {
    "who": (
        "Arjun is Co-Founder and Director of BaseThesis Labs, "
        "who signs your research agreement."
    ),
    "standing": [
        {"move": "user", "text": "He sent a tightened NDA on 24 June and waits on your comments."}
    ],
    "next": "Review and sign the tightened NDA of 24 June.",
    "sections": {},
    "written": TODAY.isoformat(),
    "of": fingerprint(words_of(text_of(top))),
}
write(
    [
        Change(NOTE, "From arjun@basethesis.example: the revised NDA, for your comments.\n"),
        Change(PATH, text_of(top)),
    ],
    by="atlas",
    why="reading",
)

# The lines the desktop sends for the page (page-asks.ts, rolodexPageAsk): its role, then its body
# less its heading and an empty Uncertainties line, each once.
page = pages.read(PATH)
if page is None:
    sys.exit(f"{PATH} wasn't written")
_, body = split_page(page.text)
lines: list[str] = []
for line in ["Co-Founder and Director", *body.split("\n")]:
    said = line.strip().lower()
    if said == f"# {NAME.lower()}" or re.fullmatch(r"uncertainties: none\.?", said):
        continue
    if line.strip() and line not in lines:
        lines.append(line)
asked = SuggestedPage(
    kind="rolodex",
    title=NAME,
    lines=[line[:500] for line in lines[:80]],
    subject=PageSubject(kind="rolodex", id=PATH),
)
now = moment.now(UTC)
users_day = now.astimezone(config.rep_timezone() or UTC).date().isoformat()
with closing(db.connect()) as database:
    key = _key(asked, users_day, ground_of(database, asked, now=now))
    page_suggestions.keep(database, key, ASKS, now=now.timestamp())
print(f"seeded {PATH} and its {len(ASKS)} suggestions")
