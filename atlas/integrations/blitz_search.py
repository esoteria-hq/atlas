"""What Atlas asks Blitz's searches and what they answer, as Blitz's published API lays them out
(`docs.blitz-api.ai/api-reference/v2.openapi.json`): the company criteria company search
(`/v2/search/companies`), hiring search (`/v2/company/tam-by-jobs`) and people search
(`/v2/search/people`) take, the hiring and people criteria, and the companies and people their
answers hold. Only criteria given go into a body: Blitz refuses a field it doesn't take (422)."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from atlas.integrations.json_shapes import json_object, json_objects

type Body = dict[str, Any]

# The most results one page of a Blitz search holds, and the most companies a people search names.
PAGE = 50


@dataclass(frozen=True)
class CompanyFilters:
    """Which companies: by industry (LinkedIn's names), keywords, size, headquarters, funding and
    revenue."""

    industries: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()
    exclude_keywords: tuple[str, ...] = ()
    # Blitz's employee ranges ("11-50"), and a headcount range.
    sizes: tuple[str, ...] = ()
    employees_min: int | None = None
    employees_max: int | None = None
    # Headquarters: country codes (ISO alpha-2), states and cities.
    hq_countries: tuple[str, ...] = ()
    hq_states: tuple[str, ...] = ()
    hq_cities: tuple[str, ...] = ()
    # The last funding round's type ("Series A") and earliest year; total funding and revenue,
    # in US dollars.
    funding_stages: tuple[str, ...] = ()
    funded_since: int | None = None
    total_funding_min: int | None = None
    total_funding_max: int | None = None
    revenue_min: int | None = None
    revenue_max: int | None = None

    def is_empty(self) -> bool:
        return self == CompanyFilters()

    def by_funding_or_revenue(self) -> bool:
        """Whether it names funding or revenue, which a hiring search can't filter by."""
        money = (self.funded_since, self.total_funding_min, self.total_funding_max)
        return bool(self.funding_stages) or any(
            each is not None for each in (*money, self.revenue_min, self.revenue_max)
        )

    def body(self) -> Body:
        """The `company` criteria of a company or people search."""
        body: Body = {}
        _words(body, "industry", self.industries)
        _words(body, "keywords", self.keywords, self.exclude_keywords)
        if self.sizes:
            body["employee_range"] = list(self.sizes)
        _between(body, "employee_count", self.employees_min, self.employees_max)
        _words(body, "last_funding_type", self.funding_stages)
        _between(body, "last_funding_year", self.funded_since, None)
        _between(body, "total_funding", self.total_funding_min, self.total_funding_max)
        _between(body, "revenue", self.revenue_min, self.revenue_max)
        hq: Body = {}
        _words(hq, "city", self.hq_cities)
        _words(hq, "state", self.hq_states)
        if self.hq_countries:
            hq["country_code"] = list(self.hq_countries)
        if hq:
            body["hq"] = hq
        return body

    def hiring_body(self) -> Body:
        """The `company` criteria of a hiring search, which takes the size, keywords, industry
        and headquarters only (its country codes as include words)."""
        body: Body = {}
        _words(body, "industry", self.industries)
        _words(body, "keywords", self.keywords, self.exclude_keywords)
        if self.sizes:
            body["size"] = {"include": list(self.sizes)}
        _between(body, "employee_count", self.employees_min, self.employees_max)
        hq: Body = {}
        _words(hq, "city", self.hq_cities)
        _words(hq, "state", self.hq_states)
        _words(hq, "country_code", self.hq_countries)
        if hq:
            body["hq"] = hq
        return body


@dataclass(frozen=True)
class Hiring:
    """Companies hiring now: job titles they post (keywords; `[Exact]` in brackets), within the
    last days given."""

    titles: tuple[str, ...] = ()
    within_days: int | None = None

    def is_empty(self) -> bool:
        return self == Hiring()

    def body(self) -> Body:
        body: Body = {}
        _words(body, "title", self.titles)
        if self.within_days is not None:
            body["date_posted"] = {"last_days": self.within_days}
        return body


@dataclass(frozen=True)
class PeopleFilters:
    """Which people: by title (keywords; `[Exact]` in brackets), level, department (Blitz's job
    functions), where they are and whether they started there in the last 90 days."""

    titles: tuple[str, ...] = ()
    exclude_titles: tuple[str, ...] = ()
    levels: tuple[str, ...] = ()
    functions: tuple[str, ...] = ()
    countries: tuple[str, ...] = ()
    cities: tuple[str, ...] = ()
    recent_hires: bool = False

    def is_empty(self) -> bool:
        return self == PeopleFilters()

    def body(self) -> Body:
        """The `people` criteria of a people search."""
        body: Body = {}
        _words(body, "job_title", self.titles, self.exclude_titles)
        if self.levels:
            body["job_level"] = list(self.levels)
        if self.functions:
            body["job_function"] = list(self.functions)
        location: Body = {}
        _words(location, "city", self.cities)
        if self.countries:
            location["country_code"] = list(self.countries)
        if location:
            body["location"] = location
        if self.recent_hires:
            body["is_recent_hire"] = True
        return body

    def employee_finder_body(self) -> Body:
        """The criteria the employee finder takes beside its company: level, department, country
        and recent hires (no titles)."""
        body: Body = {}
        if self.levels:
            body["job_level"] = list(self.levels)
        if self.functions:
            body["job_function"] = list(self.functions)
        if self.countries:
            body["country_code"] = list(self.countries)
        if self.recent_hires:
            body["is_recent_hire"] = True
        return body


@dataclass(frozen=True)
class Company:
    """A company a search found: its name, LinkedIn page, web address (a domain), industry,
    size, headquarters, and how many matching jobs it posts (a hiring search's; else None)."""

    name: str
    linkedin: str
    website: str
    industry: str
    size: str
    place: str
    hiring: int | None = None


@dataclass(frozen=True)
class Person:
    """A person a search found: their name, LinkedIn profile and where they are, with the job
    that matched (its title, company, the company's LinkedIn page and web address)."""

    name: str
    linkedin: str
    place: str
    title: str
    company: str
    company_linkedin: str
    website: str


@dataclass(frozen=True)
class Page[T]:
    """One page of a search: what it found, where the next page starts (None: no more), the
    records Blitz counted and its id for the request."""

    found: list[T]
    next: str | None
    records: int
    request_id: str | None


def companies_of(answer: Body, *, hiring: bool = False) -> list[Company]:
    """The companies a company search's answer holds, or a hiring search's with their jobs."""
    found: list[Company] = []
    for result in json_objects(answer.get("results")):
        each = json_object(result.get("company")) if hiring else result
        name = _text(each.get("name"))
        if not name:
            continue
        hq = json_object(each.get("hq"))
        jobs = result.get("matched_jobs")
        found.append(
            Company(
                name=name,
                linkedin=_text(each.get("linkedin_url")),
                website=_text(each.get("domain")),
                industry=_text(each.get("industry")),
                size=_text(each.get("size")),
                place=_place(hq.get("city"), hq.get("state"), hq.get("country_name")),
                hiring=int(jobs) if hiring and isinstance(jobs, int | float) else None,
            )
        )
    return found


def people_of(answer: Body, *, at: Sequence[str] = ()) -> list[Person]:
    """The people a people search's or the employee finder's answer holds, each with their
    current job at one of the companies `at` (LinkedIn pages) when it names them, else their
    first current job."""
    found: list[Person] = []
    for result in json_objects(answer.get("results")):
        name = _text(result.get("full_name"))
        if not name:
            continue
        job = _job(json_objects(result.get("experiences")), at)
        where = json_object(result.get("location"))
        found.append(
            Person(
                name=name,
                linkedin=_text(result.get("linkedin_url")),
                place=_place(where.get("city"), where.get("state_code"), where.get("country_code")),
                title=_text(job.get("job_title")),
                company=_text(job.get("company_name")),
                company_linkedin=_text(job.get("company_linkedin_url")),
                website=_text(job.get("company_domain")),
            )
        )
    return found


def _job(experiences: list[Body], at: Sequence[str]) -> Body:
    current = [each for each in experiences if each.get("job_is_current") is not False]
    named = [each for each in current if each.get("company_linkedin_url") in at]
    return (named or current or experiences or [{}])[0]


def _words(body: Body, field: str, include: Sequence[str], exclude: Sequence[str] = ()) -> None:
    words: Body = {}
    if include:
        words["include"] = list(include)
    if exclude:
        words["exclude"] = list(exclude)
    if words:
        body[field] = words


def _between(body: Body, field: str, least: int | None, most: int | None) -> None:
    span: Body = {}
    if least is not None:
        span["min"] = least
    if most is not None:
        span["max"] = most
    if span:
        body[field] = span


def _place(*parts: object) -> str:
    return ", ".join(part.strip() for part in parts if isinstance(part, str) and part.strip())


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""
