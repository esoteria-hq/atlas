"""An added line never says a phrase `glossary_words.json` avoids, but names its term instead.

The file maps each avoided phrase, lowercased, to the term to say. Only multi-word phrases are
listed: a single word (card, task) has too many honest uses. The phrases already common when the
rule began were left out of the list. `check_changes` runs this on the lines a change adds; a line
marked `allow-word: glossary` (a quotation) passes.
"""

import json
import re
from pathlib import Path

ALLOW = "allow-word: glossary"
# The list itself, Atlas's bundled skills, and verbatim marketplace templates (others' words).
EXEMPT = (
    "atlas/marketplace_templates/bots/",
    "atlas/marketplace_templates/index.json",
    "scripts/glossary_words.json",
    "skills/",
    "THIRD_PARTY_NOTICES.md",
    "tests/scripts/test_glossary_words.py",
)


def avoided(root: Path) -> dict[str, str]:
    """Each refused phrase, lowercased, with the term to say instead."""
    listed = root / "scripts" / "glossary_words.json"
    if not listed.is_file():
        return {}
    return {phrase.lower(): term for phrase, term in json.loads(listed.read_text()).items()}


def problems(root: Path, added: dict[str, list[tuple[int, str]]]) -> list[str]:
    phrases = avoided(root)
    if not phrases:
        return []
    pattern = re.compile(
        r"(?<![\w-])("
        + "|".join(map(re.escape, sorted(phrases, key=len, reverse=True)))
        + r")(?![\w-])",
        re.IGNORECASE,
    )
    found: list[str] = []
    for path, lines in added.items():
        if path.startswith(EXEMPT):
            continue
        for number, text in lines:
            if ALLOW in text:
                continue
            for match in pattern.finditer(text):
                term = phrases[match.group(1).lower()]
                found.append(f'{path}:{number}: "{match.group(1)}": say {term} instead')
    return found
