"""The pages tied to a Rolodex change that still say a figure it replaced: a correction made on
one page (an amount, a date, a count, in its words or in a deal of its top block) names the linked
pages still holding the old figure, however each spells it ("40000", "40,000", "40k"), so the run
brings them in line in the same ask rather than leaving the person's page saying what the
company's no longer does."""

from collections.abc import Mapping
from typing import Any, TypedDict, cast

import yaml

from atlas.store import rolodex_pages as pages
from atlas.store.rolodex_figures import figures as _figures
from atlas.store.rolodex_figures import value as _value
from atlas.store.rolodex_top_block import is_page_path, split_page, top_fields

# A deal's fields that state a figure.
_DEAL_FIGURES = ("amount", "close")


class StillSaid(TypedDict):
    """A tied page and the replaced figures it still holds."""

    path: str
    words: list[str]


def still_said(before: Mapping[str, str], after: Mapping[str, str | None]) -> list[StillSaid]:
    """Each page tied to a changed page (`before` its old text, `after` its new; None deleted),
    outside the change, that still holds a figure the change took out of that page: its path and
    those figures as that page writes them, by path."""
    replaced: dict[str, set[str]] = {}
    for path, old in before.items():
        new = after.get(path) or ""
        gone = (set(_figures(old)) - set(_figures(new))) | _deal_figures_changed(old, new)
        if gone:
            replaced[path] = gone
    found: dict[str, set[str]] = {}
    for path, gone in replaced.items():
        links_to, linked_from = pages.links(path)
        for tied in {*links_to, *linked_from} - set(after):
            page = pages.read(tied) if is_page_path(tied) else None
            if page is None:
                continue
            held = {words for value, words in _figures(page.text).items() if value in gone}
            if held:
                found.setdefault(tied, set()).update(held)
    return [StillSaid(path=path, words=sorted(words)) for path, words in sorted(found.items())]


def _deal_figures_changed(old: str, new: str) -> set[str]:
    """The values of a deal's figures (its amount, its close date) the change replaced in the
    top block, by deal name: a corrected amount is replaced even where the page's words keep
    the old one as history."""
    before, after = _deals(old), _deals(new)
    gone: set[str] = set()
    for name, deal in before.items():
        for field in _DEAL_FIGURES:
            was, now = deal.get(field), after.get(name, {}).get(field)
            if was is not None and str(was) != str(now):
                gone.add(_value(str(was), None))
    return gone


def _deals(text: str) -> dict[str, dict[str, Any]]:
    raw, _ = split_page(text)
    try:
        fields: object = top_fields(raw) if raw else None
    except yaml.YAMLError:
        return {}
    deals = cast(dict[str, Any], fields).get("deals") if isinstance(fields, dict) else None
    if not isinstance(deals, list):
        return {}
    named = [cast(dict[str, Any], d) for d in cast(list[object], deals) if isinstance(d, dict)]
    return {str(deal["name"]): deal for deal in named if "name" in deal}
