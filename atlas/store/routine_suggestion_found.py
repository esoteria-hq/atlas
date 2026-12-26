"""What a routine suggestion's evidence check found (`Found`): its sentence, the Rolodex pages it
names and what is at stake; and the words every check says it in."""

import datetime
import sqlite3
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from atlas.config import rep_timezone
from atlas.store import rolodex_pages, worth
from atlas.store.rolodex_page_index import IndexedPage
from atlas.store.rolodex_people import Listing
from atlas.store.worth import Worth

# The most Rolodex pages a suggestion names: the tile draws two faces, the card three names.
MOST_SUBJECTS = 3


@dataclass(frozen=True)
class Subject:
    """A Rolodex page a suggestion's evidence names: a person or a company."""

    name: str
    # Its path in the Rolodex: `people/<slug>.md` or `companies/<slug>.md`.
    page: str


@dataclass(frozen=True)
class Found:
    """What a check found in the user's work: its sentence, the pages it names (most relevant
    first, `MOST_SUBJECTS` at most) and what is at stake, the largest open deal behind it with
    an amount; none when no deal is behind it or none has one."""

    evidence: str
    subjects: tuple[Subject, ...] = ()
    figure: Worth | None = None


type Check = Callable[[sqlite3.Connection, float, Listing], Found | None]


def subjects_of(pages: Iterable[IndexedPage]) -> tuple[Subject, ...]:
    """The first `MOST_SUBJECTS` of `pages`, each once, in order."""
    found: list[Subject] = []
    for page in pages:
        if len(found) == MOST_SUBJECTS:
            break
        if all(each.page != page.path for each in found):
            found.append(Subject(page.name, page.path))
    return tuple(found)


def people_worth(pages: Iterable[IndexedPage], listing: Listing) -> Worth | None:
    """The largest open deal any of `pages`' people is on, with an amount; None when none is."""
    return worth.worth_of_people([page.path for page in pages], listing=listing)


def named_at_work(page: IndexedPage) -> str:
    """The person's name, with their company's when the Rolodex has its page."""
    company = str(page.top.get("company") or "")
    at = rolodex_pages.indexed(company if company.endswith(".md") else f"{company}.md")
    return f"{page.name} at {at.name}" if company and at else page.name


def listed(words: list[str]) -> str:
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def counted(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def user_day(now: float) -> datetime.date:
    """The user's day at `now`, in their time zone: a deal's close date is a day of theirs."""
    return datetime.datetime.fromtimestamp(now, rep_timezone() or datetime.UTC).date()
