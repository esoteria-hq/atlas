"""Rolodex pages for tests: a person's or a company's page written as a reading would, top block
and all, so a feature that reads the pages is fed from them."""

import datetime
import re
from typing import Any

import yaml

from atlas.store.rolodex_pages import Change, read, write


def person(name: str, *handles: str, slug: str | None = None, **fields: Any) -> Change:
    """`people/<slug>.md` (the name's slug unless given) for `name`, with `handles` and any other
    top-block `fields`."""
    top = {"kind": "person", "name": name, "handles": list(handles), **fields}
    return _page(f"people/{slug or _slug(name)}.md", top)


def company(name: str, **fields: Any) -> Change:
    """`companies/<slug>.md` for `name`, with any other top-block `fields` (deals among them)."""
    return _page(f"companies/{_slug(name)}.md", {"kind": "company", "name": name, **fields})


def keep(*pages: Change) -> None:
    """Writes `pages` as one reading's change, over the pages as they stand."""
    write(
        [Change(p.path, p.text, now.version if (now := read(p.path)) else None) for p in pages],
        by="atlas",
        why="reading",
    )


def note(path: str, text: str) -> Change:
    """A source note at `path` (`raw/<yyyy>/<mm>/<id>.md`)."""
    return Change(path, text)


def _page(path: str, fields: dict[str, Any]) -> Change:
    fields.setdefault("updated", datetime.date(2026, 10, 9))
    top = yaml.safe_dump(fields, sort_keys=False, allow_unicode=True)
    return Change(path, f"---\n{top}---\n\n# {fields['name']}\n\nUncertainties: none.\n")


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
