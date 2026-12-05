"""index.md's lines and the page each belongs to."""

import re

from atlas.store.rolodex_top_block import PAGE_LINK

_INDEX_LINK = re.compile(rf"(?<![\w./:-])(?:\.\.?/)?({PAGE_LINK})(?:\.md)?")
_CONTINUES = re.compile(r"[ \t]+(?![-*+][ \t]|[0-9]+[.)][ \t])\S")


def index_entry(line: str) -> str | None:
    """The page an index.md line lists: the first it links to, else the first it names; None for a
    heading or no page."""
    if line.lstrip().startswith("#"):
        return None
    links = [at for at in (line.find("[["), line.find("](")) if at >= 0]
    found = _INDEX_LINK.search(line, min(links, default=0))
    return found.group(1) + ".md" if found else None


def index_lines(text: str) -> list[tuple[str, str | None]]:
    """Each line of index.md (line ending kept) with its page: the page it lists, the page of the
    line above for an indented line carrying it on, None for a heading, a blank line or any
    other."""
    owned: list[tuple[str, str | None]] = []
    owner: str | None = None
    for line in text.splitlines(keepends=True):
        owner = index_entry(line) or (owner if _CONTINUES.match(line) else None)
        owned.append((line, owner))
    return owned
