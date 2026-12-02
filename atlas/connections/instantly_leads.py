"""Instantly's leads through a connection: everyone in a campaign (`POST /leads/list`, a page of
100 at a time), and which of some leads are people the rep left out, the one check every adding
and launching makes before anything reaches them."""

import sqlite3
from collections.abc import Sequence
from typing import Any, cast

from atlas.connections.instantly_drafts import prospect_of
from atlas.connections.reach import Reach
from atlas.integrations.errors import ProviderError
from atlas.store.left_out import left_out_people
from atlas.store.prospects import is_left_out

type Json = dict[str, Any]

# The most leads Instantly lists a page.
_PER_PAGE = 100


async def campaign_leads(reach: Reach, campaign_id: str) -> list[Json]:
    """Every lead in the campaign, in Instantly's order. Raises ProviderError, httpx errors."""
    found: list[Json] = []
    cursor: str | None = None
    seen: set[str] = set()
    while True:
        body: Json = {"campaign": campaign_id, "limit": _PER_PAGE}
        body |= {"starting_after": cursor} if cursor else {}
        page = await reach.instantly().request(reach, "POST", "/leads/list", body=body)
        given: object = page.get("items")
        if not isinstance(given, list) or any(
            not isinstance(lead, dict) or not cast(Json, lead).get("email")
            for lead in cast(list[object], given)
        ):
            raise ProviderError(
                "failed", "The provider lead listing is incomplete; try again later."
            )
        listed = cast(list[Json], given)
        found.extend(listed)
        following: object = page.get("next_starting_after")
        if not following:
            return found
        if not listed or not isinstance(following, str) or following in seen:
            raise ProviderError(
                "failed", "The provider lead listing is incomplete; try again later."
            )
        seen.add(following)
        cursor = following


def without_left_out(
    database: sqlite3.Connection, leads: Sequence[Json]
) -> tuple[list[Json], list[str]]:
    """`leads` without anyone the rep left out (by email, or name at the same company), and
    those left out, each by their email (else their name)."""
    left_out = left_out_people(database)
    keeping: list[Json] = []
    dropped: list[str] = []
    for lead in leads:
        person = prospect_of(lead)
        if is_left_out(person, left_out):
            dropped.append(person.email or person.name)
        else:
            keeping.append(lead)
    return keeping, dropped
