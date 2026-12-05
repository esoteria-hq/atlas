"""An added line never says a phrase GLOSSARY.md lists under _Avoid_, but names its term instead.

Only multi-word phrases with no note in parentheses are refused: a single word (card, task) has
too many honest uses, and a note says when the phrase is fine. Phrases already common before this
rule are listed in `glossary_words_used.txt`; each is a place where the glossary and the code
disagree, to settle one way or the other. `check_changes` runs this on the lines a change adds; a
line marked `allow-word: glossary` (a quotation) passes.
"""

import re
from pathlib import Path

ALLOW = "allow-word: glossary"
# The glossary itself, and Atlas's bundled skills, which are mostly others' words.
EXEMPT = (
    "GLOSSARY.md",
    "skills/",
    "THIRD_PARTY_NOTICES.md",
    "scripts/glossary_words_used.txt",
    "tests/scripts/test_glossary_words.py",
)
_ENTRY = re.compile(r"^\*\*(.+?)\*\*:\s*$", re.M)
_AVOID = re.compile(r"^_Avoid_:\s*(.+)$", re.M)
_PHRASE = re.compile(r"[A-Za-z][A-Za-z' -]*[A-Za-z]")


def avoided(root: Path) -> dict[str, str]:
    """Each refused phrase, lowercased, with the term to say instead."""
    glossary, listed_used = root / "GLOSSARY.md", root / "scripts" / "glossary_words_used.txt"
    if not glossary.is_file():
        return {}
    parts = _ENTRY.split(glossary.read_text())
    terms = {parts[i].strip().lower() for i in range(1, len(parts), 2)}
    used = {
        line.strip().lower()
        for line in (listed_used.read_text().splitlines() if listed_used.is_file() else [])
        if line.strip() and not line.startswith("#")
    }
    phrases: dict[str, str] = {}
    for i in range(1, len(parts), 2):
        listed = _AVOID.search(parts[i + 1])
        if not listed:
            continue
        for phrase in re.split(r",\s*(?![^()]*\))", listed.group(1)):
            phrase = phrase.strip().rstrip(".").lower()
            if (
                _PHRASE.fullmatch(phrase)
                and len(phrase.split()) > 1
                and phrase not in terms
                and phrase not in used
            ):
                phrases.setdefault(phrase, parts[i].strip())
    return phrases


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
                found.append(f'{path}:{number}: "{match.group(1)}": GLOSSARY.md calls it {term}')
    return found
