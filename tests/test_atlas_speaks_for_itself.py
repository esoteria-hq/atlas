"""Atlas's code, docs and skills describe Atlas on its own terms: the product names listed under
`names` in tests/outside_words.json stay out of every tracked text file except the few that hold a
real identifier containing one. The public repository leaves that file out (.gitignore), so there
the check has no names to look for.
"""

import fnmatch
import re
import subprocess
from collections.abc import Collection
from pathlib import Path

from tests.outside_words import words

ROOT = Path(__file__).resolve().parent.parent

# Real identifiers that hold a listed name: xAI's research model, vendors' published
# API descriptions, and X's own helper repository.
IDENTIFIERS = (
    "atlas/api/research.py",
    "atlas/integrations/catalogues/*/*.json",
    "docs/adr/2026-10-11-*-search-remains-unavailable-without-a-hard-charge-bound.md",
    "docs/specs/2026-10-11-public-research-*.md",
    "skills/x-official-x-mcp-guide/SKILL.md",
    "tests/api/test_ws_public_research.py",
)

_WORD = re.compile(r"[a-z0-9]+")


def names_in(text: str, names: Collection[str]) -> bool:
    """Whether a word of `text`, or two neighbouring words run together, is one of `names`."""
    found = _WORD.findall(text.lower())
    pairs = (a + b for a, b in zip(found, found[1:], strict=False))
    return any(word in names for word in (*found, *pairs))


def _tracked() -> list[str]:
    listed = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True
    ).stdout
    return [p for p in listed.decode().split("\0") if p]


def test_the_check_finds_a_name_alone_and_run_together() -> None:
    names = {"acmebot"}

    assert names_in("as Acme Bot does", names)
    assert names_in("see acme-bot", names)
    assert names_in("ACMEBOT", names)
    assert not names_in("an acme tunnel to the bot museum", {"acmeb"})


def test_no_tracked_file_outside_the_identifiers_names_another_product() -> None:
    names = {name.lower().replace(" ", "") for name in words("names")}
    found: list[str] = []
    for path in _tracked() if names else []:
        if any(fnmatch.fnmatch(path, pattern) for pattern in IDENTIFIERS):
            continue
        try:
            text = (ROOT / path).read_text(encoding="utf-8")
        except (UnicodeDecodeError, FileNotFoundError, IsADirectoryError):
            continue
        if names_in(text, names):
            found.append(path)

    assert not found, (
        "describe Atlas's own behaviour here instead of naming the product it was compared "
        f"with: {found}"
    )
