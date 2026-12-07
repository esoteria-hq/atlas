"""Tests' people as Rolodex pages: someone with a page, and someone Left out on theirs."""

import datetime
import re
from collections.abc import Mapping

import yaml

from atlas.store.rolodex_pages import Change, write
from atlas.store.rolodex_people import LeftOutBy, leave_out

TODAY = datetime.date(2026, 10, 23)

_UPDATED = datetime.date(2026, 10, 23)


def person(
    name: str, *handles: str, company: str | None = None, relationship: str | None = None
) -> str:
    """A page for `name` holding `handles`, at `company` (its page made too), with
    `relationship` to the user; its path."""
    path = f"people/{_slug(name)}.md"
    top: dict[str, object] = {"kind": "person", "name": name, "handles": list(handles)}
    if relationship:
        top["relationship"] = relationship
    changes: list[Change] = []
    if company:
        top["company"] = f"companies/{_slug(company)}"
        firm = {"kind": "company", "name": company, "updated": _UPDATED}
        changes.append(Change(f"companies/{_slug(company)}.md", _page(firm, company)))
    changes.append(Change(path, _page({**top, "updated": _UPDATED}, name)))
    write(changes, by="atlas", why="a test's person")
    return path


def left_out(address: str, *, by: LeftOutBy, why: str = "", name: str | None = None) -> str:
    """The person at `address` Left out (their page made when they have none); its path."""
    return leave_out(
        address,
        by=by,
        why=why,
        source="chat" if by == "user" else "raw/2026/10/reply.md",
        name=name,
        users_word="leave them out" if by == "user" else None,
        today=TODAY,
    )


def _page(top: Mapping[str, object], name: str) -> str:
    return f"---\n{yaml.safe_dump(top, sort_keys=False)}---\n\n# {name}\n\nUncertainties: none.\n"


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
