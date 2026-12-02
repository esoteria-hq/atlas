"""Brief notes kept before 2026-11-04 move, once, into the user's own version of each brief's skill
(docs/adr/2026-11-04-a-lasting-change-is-the-users-own-skill.md): the version loads wherever the
skill does, in a chat's write-up as in the brief's own run, which a note never reached. Each run
reads what is there: a note already in the version is not written again, and a note is forgotten
only once its version is saved, so an engine stopped halfway finishes on its next start."""

import base64
import sqlite3

from atlas.api.brief_execution import SKILLS
from atlas.skills import catalog, management
from atlas.store import brief_notes
from atlas.store.brief_notes import BRIEFS

HEADING = "## The user's own way"
_WINS = (
    "These are the user's own changes. They win over everything above wherever the two differ, "
    "the layout, order and length included."
)


def move(database: sqlite3.Connection) -> None:
    """Write each brief's notes into the user's version of its skill, then forget them. A brief
    whose version can't be saved keeps its notes for the next start."""
    for brief in BRIEFS:
        notes = brief_notes.notes(database, brief)
        if not notes:
            continue
        current = catalog.load(SKILLS[brief])
        content = str(current["content"]).rstrip("\n")
        missing = [n.text for n in notes if f"- {n.text}" not in content]
        if missing:
            if HEADING not in content:
                content += f"\n\n{HEADING}\n\n{_WINS}\n"
            content += "".join(f"\n- {text}" for text in missing) + "\n"
            try:
                management.install(
                    {"SKILL.md": base64.b64encode(content.encode()).decode()},
                    expected_version=current["version"]
                    if current["origin"] == "personal"
                    else None,
                )
            except (ValueError, OSError):
                continue
        for note in notes:
            brief_notes.forget(database, note.id)
