"""Getting work emails from Apollo, which spends the user's credits. Phone numbers are never asked
for: Apollo sends them later, to a web address Atlas doesn't have."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, cast

from atlas.connections.apollo_people import prospect_of
from atlas.connections.reach import Reach
from atlas.integrations.json_shapes import json_object
from atlas.store.prospects import Prospect

PER_MATCH = 10
CREDITS_PER_EMAIL = 1.0


@dataclass(frozen=True)
class FoundEmail:
    email: str
    status: str
    person: Prospect = Prospect(name="")


@dataclass(frozen=True)
class Matched:
    """Each person's email in the order asked, and the credits Apollo said the call spent (None when
    it didn't say)."""

    found: list[FoundEmail]
    credits: float | None


async def match_emails(reach: Reach, people: Sequence[Prospect]) -> Matched:
    """Matched by Apollo person id alone, so an email only lands on the person Apollo says it is
    for; someone without an id isn't asked (nothing spent). Raises ProviderError, or httpx errors
    when Apollo doesn't answer; after a 5xx or no answer it may have spent."""
    if len(people) > PER_MATCH:
        raise ValueError(f"Apollo matches at most {PER_MATCH} people a call.")
    asked = [person for person in people if person.apollo_id]
    if not asked:
        return Matched([_email(None) for _ in people], 0.0)
    details = [{"id": person.apollo_id} for person in asked]
    arguments = {"details": details, "reveal_personal_emails": False}
    answer = await reach.apollo().call(reach, "people_bulk_match", arguments)
    given = answer.get("matches")
    matches = cast(list[object], given) if isinstance(given, list) else []
    by_id = {str(m.get("id")): m for match in matches if (m := json_object(match)).get("id")}
    found = [_email(by_id.get(person.apollo_id) if person.apollo_id else None) for person in people]
    credits = answer.get("credits_consumed")
    spent = float(credits) if isinstance(credits, int | float) else None
    return Matched(found, spent)


async def credits_left(reach: Reach) -> float | None:
    """None when Apollo's answer doesn't say. Raises ProviderError, or httpx errors when Apollo
    doesn't answer."""
    answer = await reach.apollo().call(reach, "credit_usage", {})
    lead = json_object(json_object(answer.get("credit_usage_stats")).get("lead_credit"))
    left = lead.get("left_over")
    return float(left) if isinstance(left, int | float) and not isinstance(left, bool) else None


def _email(match: dict[str, Any] | None) -> FoundEmail:
    if match is None:
        return FoundEmail("", "not_found")
    email = match.get("email")
    status = match.get("email_status")
    address = email.strip() if isinstance(email, str) else ""
    word = status if isinstance(status, str) and status else ("unverified" if address else "")
    return FoundEmail(address, word or "unavailable", prospect_of(match))
