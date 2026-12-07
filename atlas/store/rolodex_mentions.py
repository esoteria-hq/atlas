"""The Rolodex pages whose text a pattern finds, for a question no word search answers."""

import re

from atlas import paths
from atlas.store import rolodex_pages
from atlas.store.rolodex_page_index import IndexedPage


def mentioning(pattern: re.Pattern[str], limit: int) -> list[tuple[IndexedPage, str]]:
    """The first `limit` pages, by name, whose text `pattern` finds; none when there is no Rolodex.
    It reads every page, so call it off the event loop."""
    if not rolodex_pages.made():
        return []
    folder = paths.rolodex_dir()
    found: list[tuple[IndexedPage, str]] = []
    for page in rolodex_pages.listed():
        text = rolodex_pages.text_in(folder, page.path) or ""
        if pattern.search(text):
            found.append((page, text))
            if len(found) == limit:
                break
    return found
