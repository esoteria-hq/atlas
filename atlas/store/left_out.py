"""The people the user left out: Atlas drafts nothing to them and never keeps them on a prospect
list."""

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from email.utils import getaddresses

from atlas.store import rolodex_pages as pages
from atlas.store import rolodex_people
from atlas.store.db import transaction
from atlas.store.rolodex_people import LeftOut
from atlas.store.rolodex_rules import is_address


@dataclass(frozen=True)
class LeftOutPerson:
    # Lowercase; empty when only the name and company are known.
    email: str
    name: str
    company: str


def leave_out(
    database: sqlite3.Connection,
    *,
    email: str = "",
    name: str = "",
    company: str = "",
    now: float,
) -> None:
    with transaction(database):
        database.execute(
            "INSERT INTO left_out_people (email, name, company, left_out_at) VALUES (?, ?, ?, ?)",
            (email.strip().lower(), name.strip(), company.strip(), now),
        )


def left_out_people(database: sqlite3.Connection) -> list[LeftOutPerson]:
    """The campaign-only list, then each Left out page once per email address on it (once with no
    address when it holds none)."""
    found = database.execute("SELECT email, name, company FROM left_out_people ORDER BY id")
    legacy = [LeftOutPerson(*row) for row in found.fetchall()]
    return legacy + _from_pages()


def left_out_among(handles: Sequence[str]) -> list[tuple[str, LeftOut]]:
    """Each Left out handle, an email address lowercase and any other as written, matched as the
    Rolodex compares handles; an entry may hold a whole header ("Bob <bob@x.com>, Carol ...")."""
    if not pages.made():
        return []
    written = [found for entry in handles for found in _people_in(entry)]
    return list(rolodex_people.left_out_of(dict.fromkeys(written)).items())


def _people_in(entry: str) -> list[str]:
    """Python's email header parsing would mangle a handle without "@", like "(415) 555-0199"."""
    if "@" not in entry:
        return [entry.strip()]
    found = [address.lower() for _, address in getaddresses([entry]) if "@" in address]
    return found or [entry.strip().lower()]


def refusal(address: str, left: LeftOut, *, of_every: str = "draft") -> str:
    """Words for the model, about "the user"; the user's own are
    `approval_authority.refusal_to_user`."""
    why = f" ({left.why})" if left.why else ""
    if not left.user_can_lift:
        return (
            f"Atlas leaves {left.name} ({address}) out of every {of_every}: they asked not to be"
            f" written to{why}."
        )
    return (
        f"Atlas leaves {left.name} ({address}) out of every {of_every}: the user asked it"
        f" to{why}. The user can lift it by telling Atlas to write to them again."
    )


def left_out_pages() -> list[LeftOut]:
    """Nobody before the Rolodex is started; this never starts it."""
    return rolodex_people.left_out_pages() if pages.made() else []


def _from_pages() -> list[LeftOutPerson]:
    left = left_out_pages()
    if not left:
        return []
    every = {page.path: page for page in pages.listed()}
    found: list[LeftOutPerson] = []
    for person in left:
        page = every.get(person.path)
        company = every.get(f"{page.top.get('company')}.md") if page else None
        emails = [handle for handle in person.handles if is_address(handle)]
        found += [
            LeftOutPerson(email, person.name, company.name if company else "")
            for email in emails or [""]
        ]
    return found
