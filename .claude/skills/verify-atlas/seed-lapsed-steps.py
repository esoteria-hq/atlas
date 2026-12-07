"""A lapsed step's precondition: three Rolodex pages through the engine's own writer. Jai, a vendor
last in touch 32 weeks ago who wrote last, with the user's step and an overview naming it as next
(the reported page); Dana, a client in touch 6 days ago owing the same kind of step; Omar, as quiet
as Jai with a step due in 13 days. Dates count from today. Run with ATLAS_HOME set to the run's
home."""

import datetime
import os
import sys
from pathlib import Path

import yaml

from atlas.store.rolodex_overview import fingerprint
from atlas.store.rolodex_page_checks import words_of
from atlas.store.rolodex_pages import Change, write

_HOME = os.environ.get("ATLAS_HOME", "").strip()
if not _HOME or Path(_HOME).expanduser().resolve() == (Path.home() / ".atlas").resolve():
    sys.exit("Set ATLAS_HOME to a run's profile; this never writes ~/.atlas.")

NOTE = "raw/2026/04/jai-call.md"
TODAY = datetime.date.today()


def days(n: int) -> str:
    """The day `n` days from today (before it when negative)."""
    return (TODAY + datetime.timedelta(days=n)).isoformat()


def page(slug: str, name: str, top: dict, words: str, next_step: str | None) -> Change:
    top = {"kind": "person", "name": name, **top}
    text = f"---\n{yaml.safe_dump(top, sort_keys=False)}---\n{words}"
    if next_step:
        top["overview"] = {
            "who": f"{name} works with you.",
            "standing": [{"move": "user", "text": "They asked for times for a call."}],
            "next": next_step,
            "sections": {},
            "written": TODAY.isoformat(),
            "of": fingerprint(words_of(text)),
        }
        text = f"---\n{yaml.safe_dump(top, sort_keys=False)}---\n{words}"
    return Change(f"people/{slug}.md", text)


def body(name: str) -> str:
    return (
        f"\n# {name}\n\n{name} asked when you and Sankara were free for a brief call "
        f"([email]({'../' + NOTE})).\n\nUncertainties: none.\n"
    )


write(
    [
        Change(NOTE, "From jai@silverscoop.co: when are you and Sankara free?\n"),
        page(
            "jai-wadhwani",
            "Jai Wadhwani",
            {
                "handles": ["jai@silverscoop.co"],
                "title": "Design Director",
                "relationship": "vendor",
                "last_touch": days(-224),
                "waiting_on_user": True,
                "owes": [
                    {
                        "who": "user",
                        "what": "name times for a scoping call with Sankara",
                        "source": NOTE,
                    }
                ],
                "updated": TODAY.isoformat(),
            },
            body("Jai Wadhwani"),
            "Name times for the call with him and Sankara.",
        ),
        page(
            "dana-recent",
            "Dana Recent",
            {
                "handles": ["dana@recent.co"],
                "relationship": "client",
                "last_touch": days(-6),
                "owes": [{"who": "user", "what": "send the renewal terms", "source": NOTE}],
                "updated": TODAY.isoformat(),
            },
            body("Dana Recent"),
            "Send the renewal terms.",
        ),
        page(
            "omar-ahead",
            "Omar Ahead",
            {
                "handles": ["omar@ahead.co"],
                "relationship": "vendor",
                "last_touch": days(-224),
                "owes": [
                    {
                        "who": "user",
                        "what": "send the signed contract",
                        "due": days(13),
                        "source": NOTE,
                    }
                ],
                "updated": TODAY.isoformat(),
            },
            body("Omar Ahead"),
            "Send the signed contract before it is due.",
        ),
    ],
    by="atlas",
    why="reading",
)
print("seeded jai-wadhwani, dana-recent, omar-ahead")
