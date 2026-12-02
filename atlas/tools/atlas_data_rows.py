"""Shared native-list projections for Atlas's convenient and full data operations."""

from atlas.integrations.blitz_search import Company, Person
from atlas.store.company_lists import ListedCompany
from atlas.store.prospects import Prospect


def listed_company(found: Company) -> ListedCompany:
    return ListedCompany(
        name=found.name,
        linkedin=found.linkedin,
        website=found.website,
        industry=found.industry,
        size=found.size,
        place=found.place,
        hiring=found.hiring,
    )


def prospects_of(found: list[Person]) -> list[Prospect]:
    """One row per person, even when their current roles match more than one company."""
    seen: set[str] = set()
    prospects: list[Prospect] = []
    for each in found:
        key = each.linkedin or f"{each.name}|{each.company}".casefold()
        if key in seen:
            continue
        seen.add(key)
        prospects.append(
            Prospect(
                name=each.name,
                title=each.title,
                company=each.company,
                website=each.website,
                place=each.place,
                linkedin=each.linkedin,
            )
        )
    return prospects
