"""A Rolodex page a verify-atlas seed writes, added to the page another seed already wrote at that
path rather than refused: on a joined run the seeds share companies (`seed` writes Contoso, Globex
and Fabrikam, and seed-sales-suggestions.py writes them too), so either one may run first.
"""

import datetime
from typing import Any

from atlas.store.rolodex_pages import Change, read
from atlas.store.rolodex_people import with_top_block
from atlas.store.rolodex_top_block import split_page, top_fields


def _named(value: object) -> object:
    """What makes one item of a list field the same as another: a deal by its name."""
    return value.get("name") if isinstance(value, dict) else value


def added(path: str, fields: dict[str, Any], body: str) -> Change:
    """The page at `path` with `fields`: made with `body` when no page is there; else the page as
    it is, each list field given the items it lacks (a deal by its name), each field it lacks
    given; `updated` today either way."""
    today = datetime.date.today()
    page = read(path)
    if page is None:
        return Change(path, with_top_block({**fields, "updated": today}, body))
    raw, held_body = split_page(page.text)
    held = dict(top_fields(raw or "") or {})
    for key, value in fields.items():
        if isinstance(value, list):
            have = list(held.get(key) or [])
            names = {_named(item) for item in have}
            held[key] = [*have, *(item for item in value if _named(item) not in names)]
        elif key not in held:
            held[key] = value
    held["updated"] = today
    return Change(path, with_top_block(held, held_body), page.version)
