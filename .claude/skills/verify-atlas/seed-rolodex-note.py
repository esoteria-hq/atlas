"""Leave a Rolodex note as the memory upkeep does, from the user's own words: the precondition of
a reading that applies the user's word (`features/rolodex-wiring.md`). Run with ATLAS_HOME set to
the run's home, from the repo's root:

    ATLAS_HOME=$PWD/.verify/<run>/home uv run python \
        .claude/skills/verify-atlas/seed-rolodex-note.py \
        people/theo-park.md "Don't email Theo Park again"
"""

import os
import sys
import time
from contextlib import closing
from pathlib import Path

from atlas.store import rolodex_notes
from atlas.store.db import connect

_HOME = os.environ.get("ATLAS_HOME", "").strip()
if not _HOME or Path(_HOME).expanduser().resolve() == (Path.home() / ".atlas").resolve():
    sys.exit("Set ATLAS_HOME to a run's profile (.verify/<run>/home); this never writes ~/.atlas.")

about, words = sys.argv[1], sys.argv[2]
with closing(connect()) as database:
    note = rolodex_notes.leave(
        database,
        about=about,
        kind="person",
        claim=f"The user said: {words}",
        words=words,
        source="the user's chat, read by the memory upkeep",
        left_by="upkeep",
        now=time.time(),
    )
print(f"{note.id} about {about}, left by upkeep: {words!r}")
