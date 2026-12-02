"""Seed for Stop bringing these when memory is full (PR #475 review, bug 7): the user's own
Preferences, said one by one as the page's Add keeps them, until memory refuses the next as
full. Prints how many it kept.

    infra/verify-linux/verify exec uv run python .claude/skills/verify-atlas/seed-memory-full.py
"""

import json
import os
import sys
from datetime import UTC, datetime

from atlas.memory import rep_word
from atlas.memory.store import MemoryRefused

if not os.environ.get("ATLAS_HOME", "").strip():
    sys.exit("Set ATLAS_HOME to the run's home.")

ACCOUNTS = ["Acme", "Globex", "Initech", "Umbrella", "Hooli", "Soylent", "Wonka", "Stark"]
LONG = (
    "For {} account {}, write to the champion before the economic buyer and keep the pricing"
    " thread separate from the security review."
)
SHORT = "Call {} {} first."
kept = 0
refused = None
# Long lines first, then short ones into what is left, so even a short rule finds no room.
for shape in (LONG, SHORT):
    for number in range(2000):
        words = shape.format(ACCOUNTS[number % len(ACCOUNTS)], number)
        try:
            rep_word.add_line(
                "preferences", words, at=datetime.now(UTC), kept_out=lambda _texts: None
            )
            kept += 1
        except MemoryRefused as error:
            refused = error.refusal
            break
print(json.dumps({"kept": kept, "refused": refused}))
