"""Atlas's code, docs and skills describe Atlas on its own terms: a few product names stay out of
every tracked text file except the records that say where imported material came from.

The names are kept as fingerprints (the first 16 hex digits of each lower-case name's SHA-256),
so this file doesn't spell them out. A file matches when a word, or two neighbouring words run
together, has one of the fingerprints.
"""

import fnmatch
import hashlib
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

NAMES = {
    "add92b9cde2bdbf3",
    "6cb784e0f985cba2",
    "4016c3db3bc3c731",
    "2f5e253780928b07",
    "63c74f70a9d4681c",
    "410f3f5d27a36a6f",
    "0f6bcf6f2d768b9c",
    "a4a194de8888ee53",
}

# Where a name may stand: the source records and notices of imported material, the released
# migrations (never edited), vendors' published API descriptions, and real identifiers that hold
# one (a hosted app's id and its manifest links, a public helper's repository, a research provider
# and its decision).
RECORDS = (
    "THIRD_PARTY_NOTICES.md",
    "skills/README.md",
    "skills/*/SOURCE.json",
    "skills/*/CHANGES.md",
    "skills/*/licenses/*",
    "skills/using-hosted-mcp-*/references/*",
    "skills/x-official-x-mcp-guide/SKILL.md",
    "atlas/store/migrations/*",
    "atlas/hosted_mcp_catalog.json",
    "atlas/integrations/catalogues/*/*.json",
    "atlas/tools/skill_guides.py",
    "atlas/api/research.py",
    "desktop/src/renderer/app/connectors/connector-categories.ts",
    "docs/adr/2026-10-11-grok-search-remains-unavailable-without-a-hard-charge-bound.md",
    "docs/specs/2026-10-11-public-research-*.md",
    "tests/api/test_ws_public_research.py",
    "tests/skills/*",
)

_WORD = re.compile(r"[a-z0-9]+")


def _fingerprint(word: str) -> str:
    return hashlib.sha256(word.encode()).hexdigest()[:16]


def names_in(text: str) -> bool:
    words = _WORD.findall(text.lower())
    pairs = (a + b for a, b in zip(words, words[1:], strict=False))
    return any(_fingerprint(w) in NAMES for w in (*words, *pairs))


def _tracked() -> list[str]:
    listed = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True
    ).stdout
    return [p for p in listed.decode().split("\0") if p]


def test_the_check_finds_a_name_alone_and_run_together() -> None:
    assert names_in("as " + "Gr" + "ok Bot does")
    assert names_in("see " + "gr" + "ok-bot")
    assert not names_in("an ngrok tunnel to the museum, minimise it")


def test_no_tracked_file_outside_the_records_names_another_product() -> None:
    found: list[str] = []
    for path in _tracked():
        if path == "tests/test_atlas_speaks_for_itself.py" or any(
            fnmatch.fnmatch(path, pattern) for pattern in RECORDS
        ):
            continue
        try:
            text = (ROOT / path).read_text(encoding="utf-8")
        except (UnicodeDecodeError, FileNotFoundError, IsADirectoryError):
            continue
        if names_in(text):
            found.append(path)

    assert not found, (
        "describe Atlas's own behaviour here instead of naming the product it was compared "
        f"with: {found}"
    )
