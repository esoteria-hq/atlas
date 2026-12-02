"""Finding people in Apollo: a search in Atlas's words turned into Apollo's people search filters,
asked a page at a time until enough people are found, each read as a prospect. Free: Apollo's
people search spends no credits and gives no emails, and only part of each last name ("We***r"),
the company's name and flags for the rest; bulk match (`apollo_emails`) gives the whole person."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from atlas.connections.reach import Reach
from atlas.integrations.json_shapes import json_list, json_object
from atlas.store.prospects import Prospect

# The most people Apollo gives a page, and the last page it gives (100 × 500 = 50,000 people).
PER_PAGE = 100
LAST_PAGE = 500
# The top of a company size range the rep left open: Apollo reads a range only with both ends.
MOST_EMPLOYEES = 1_000_000


@dataclass(frozen=True)
class PeopleSearch:
    """Who to find, in Atlas's words; empty means any."""

    titles: tuple[str, ...] = ()
    # Apollo's own default: titles like the ones given count too.
    similar_titles: bool = True
    seniorities: tuple[str, ...] = ()
    person_locations: tuple[str, ...] = ()
    company_locations: tuple[str, ...] = ()
    employees_min: int | None = None
    employees_max: int | None = None
    company_domains: tuple[str, ...] = ()
    keywords: str = ""

    def is_empty(self) -> bool:
        return self == PeopleSearch()

    def filters(self) -> dict[str, Any]:
        """Apollo's people search filters for this search, without paging."""
        filters: dict[str, Any] = {}
        if self.titles:
            filters["person_titles"] = list(self.titles)
            if not self.similar_titles:
                filters["include_similar_titles"] = False
        lists = (
            ("person_seniorities", self.seniorities),
            ("person_locations", self.person_locations),
            ("organization_locations", self.company_locations),
        )
        filters |= {name: list(values) for name, values in lists if values}
        if self.employees_min is not None or self.employees_max is not None:
            low, high = self.employees_min or 1, self.employees_max or MOST_EMPLOYEES
            filters["organization_num_employees_ranges"] = [f"{low},{high}"]
        if self.company_domains:
            filters["q_organization_domains_list"] = list(self.company_domains)
        if self.keywords:
            filters["q_keywords"] = self.keywords
        return filters


@dataclass(frozen=True)
class Found:
    """The people found, in Apollo's order, and how many Apollo says match in all."""

    people: list[Prospect]
    total: int


async def find_people(reach: Reach, search: PeopleSearch, *, wanted: int) -> Found:
    """Up to `wanted` people matching `search`, Apollo's pages asked in turn until there are
    enough or Apollo has no more. Raises ProviderError, httpx errors when Apollo doesn't answer."""
    per_page = min(wanted, PER_PAGE)
    people: list[Prospect] = []
    seen: set[str] = set()
    total = 0
    for page in range(1, LAST_PAGE + 1):
        arguments = search.filters() | {"page": page, "per_page": per_page}
        answer = await reach.apollo().call(reach, "people_search", arguments)
        given = _objects(answer.get("people"))
        total = _total(answer, total)
        for person in given:
            prospect = prospect_of(person)
            if prospect.apollo_id not in seen and len(people) < wanted:
                seen.add(prospect.apollo_id)
                people.append(prospect)
        if len(people) >= wanted or len(given) < per_page or page * per_page >= total:
            break
    return Found(people, max(total, len(people)))


def prospect_of(person: dict[str, Any]) -> Prospect:
    """A person as people search or bulk match gives them. A last name Apollo hid stays hidden
    in the name ("Anna We***r"), never taken for the real one; Apollo's `has_*` flags are not
    values, so what only they speak of stays empty."""
    organization = json_object(person.get("organization"))
    last = _text(person, "last_name") or _text(person, "last_name_obfuscated")
    place = (_text(person, part) for part in ("city", "state", "country"))
    return Prospect(
        name=" ".join(part for part in (_text(person, "first_name"), last) if part),
        title=_text(person, "title"),
        company=_text(organization, "name") or _text(person, "organization_name"),
        website=_domain(organization),
        place=", ".join(part for part in place if part),
        linkedin=_text(person, "linkedin_url"),
        apollo_id=_text(person, "id"),
    )


def _domain(organization: dict[str, Any]) -> str:
    domain = _text(organization, "primary_domain")
    if domain:
        return domain.lower()
    website = _text(organization, "website_url")
    host = urlsplit(website if "//" in website else f"//{website}").hostname or ""
    return host.removeprefix("www.")


def _total(answer: dict[str, Any], before: int) -> int:
    pagination = json_object(answer.get("pagination"))
    for total in (answer.get("total_entries"), pagination.get("total_entries")):
        if isinstance(total, int):
            return total
    return before


def _text(given: dict[str, Any], name: str) -> str:
    value = given.get(name)
    return value.strip() if isinstance(value, str) else ""


def _objects(value: object) -> Sequence[dict[str, Any]]:
    return [found for item in json_list(value) if (found := json_object(item))]
