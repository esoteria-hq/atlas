"""Words no prompt, skill or screen of Atlas says, beyond each guard's own: the lists in
outside_words.json beside this file, by guard. Without that file each guard checks only its own
words.
"""

import json
import re
from functools import cache
from pathlib import Path
from typing import Any

_LISTS = Path(__file__).with_name("outside_words.json")

# A machine Atlas doesn't have: "box" only as a machine; "cursor" in lower case is the pointer.
_MACHINE = r"/workspace|\b(?:the|your|a|this) box\b|\bbox-"


@cache
def _lists() -> dict[str, Any]:
    return json.loads(_LISTS.read_text()) if _LISTS.exists() else {}


def words(guard: str) -> tuple[str, ...]:
    """The words listed for `guard`; none without the file."""
    return tuple(_lists().get("words", {}).get(guard, ()))


def mapping() -> list[dict[str, Any]]:
    """Mapping entries the import rules add to `import_rules.json`'s own."""
    return list(_lists().get("mapping", []))


def outside_words(instructions: str) -> list[str]:
    """Every outside word in `instructions`: a machine Atlas doesn't have, and the listed words."""
    listed = (rf"\b{re.escape(word)}\b" for word in words("prompts"))
    return re.findall("|".join([_MACHINE, *listed]), instructions)
