"""The Rolodex pages whose text a pattern finds: each indexed page's file read as it stands, for a
question no word search answers (a time, a day), such as what counts on a deleted reminder
(`api/reminder_items`). It reads every page, so call it off the event loop."""

import re

from atlas import paths
from atlas.store import rolodex_pages
from atlas.store.rolodex_page_index import IndexedPage


def mentioning(pattern: re.Pattern[str], limit: int) -> list[tuple[IndexedPage, str]]:
    """The first `limit` pages, by name, whose text `pattern` finds, each with that text; none
    when there is no Rolodex."""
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
