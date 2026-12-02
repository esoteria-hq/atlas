"""Scripted fake of BlitzAPI's searches and lookups, served to the engine's client in-process.

The fake is an httpx transport, like the fake Tavily: `fake.client()` is the engine's `Blitz` on
it, and `fake.requests` records every request in order (its path, body, key and when it came, on
the engine's clock, so a test reads how Atlas paced them).

    fake.companies(company("Fintech 1"), company("Fintech 2"))
    fake.hiring((company("Fintech 3"), 4))
    fake.employees(company("Fintech 1"), person("Priya Shah", "Head of Sales", "Fintech 1"))
    fake.email("https://www.linkedin.com/in/priya-shah", "priya@acme.com")
    fake.email("https://www.linkedin.com/in/sam-lee", "sam@globex.com", records=2)
    fake.phone("https://www.linkedin.com/in/priya-shah", "+14155550101")
    fake.refuse_next(402, "Fair use limit reached")
    fake.refuse_next(429, "Too many requests", retry_after=30)   # with Retry-After: 30
    fake.hold_next(hold)        # the next request waits until the test releases `hold`
    fake.hold_after(2, hold)    # the one after the next two does
    fake.cut_off_next()         # the next request's connection drops before any answer
    fake.time_out_next()        # the next request never answers in time

Each answers as Blitz's published API does (`docs.blitz-api.ai/api-reference/v2.openapi.json`):
`POST /v2/search/companies` the companies scripted, `POST /v2/company/tam-by-jobs` the hiring
ones with their matched jobs, both a page of `max_results` at a time by `cursor`; `POST
/v2/search/people` the people at the companies named in `company.linkedin_url` (everyone scripted
without), by cursor; `POST /v2/search/employee-finder` the people at one company, by `page`;
`POST /v2/enrichment/email` and `/v2/enrichment/phone` a person's work email or phone from their
LinkedIn profile. Every answer carries `fair_usage` (`records_used`: one per result, or per email
or phone found, unless the script says how many; `request_id`); a search that finds nothing and a
lookup that misses count nothing. Filters are recorded, not applied: tests read them from
`requests`. A body with a field the endpoint doesn't take, or `max_results` outside 1 to 50, gets
Blitz's 422; `refuse_next(status, message, errors=)` answers the next request with that status and
Blitz's `{success: false, message, errors}`, `refuse_after(n, status, message)` the one after
the next n (`hold_after(n, hold)` holds it), `retry_after=` giving the refusal a Retry-After
header; a request without the fake's key (`KEY`) gets a 401. `refuse_next`, `hold_next`,
`cut_off_next` and `time_out_next` script the requests to come in the order they were called:
a held request (a `tests.fakes.fake_openai.Hold`) is answered as usual once released, and one cut
off or timed out raises the error httpx would, after it was recorded.
"""

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, cast

import httpx

from atlas.integrations.blitz import Blitz
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import Hold

type Json = dict[str, Any]

KEY = "blitz-test-key"

# The fields each endpoint takes, at the top of its body and inside its `company`, `people` or
# `job` criteria, as Blitz's published API lists them.
_COMPANY = frozenset(
    {
        "name",
        "industry",
        "type",
        "employee_range",
        "employee_count",
        "min_linkedin_followers",
        "revenue",
        "naics_code",
        "sic_code",
        "web_traffic",
        "ad_spend",
        "total_funding",
        "last_funding_amount",
        "last_funding_year",
        "last_funding_type",
        "lead_investors",
        "keywords",
        "founded_year",
        "mx",
        "hq",
    }
)
_PEOPLE = frozenset(
    {
        "job_title",
        "job_function",
        "job_level",
        "min_connections",
        "location",
        "education",
        "include_active_jobs",
        "include_past_jobs",
        "is_recent_hire",
    }
)
_HIRING_COMPANY = frozenset({"is_agency", "industry", "employee_count", "size", "keywords", "hq"})
_JOB = frozenset(
    {
        "title",
        "description",
        "ai_keywords",
        "field",
        "seniority",
        "employment_type",
        "work_arrangement",
        "location",
        "date_posted",
        "min_per_company",
    }
)
_TAKES: Mapping[str, Mapping[str, frozenset[str] | None]] = {
    "/v2/search/companies": {"company": _COMPANY, "max_results": None, "cursor": None},
    "/v2/company/tam-by-jobs": {
        "job": _JOB,
        "company": _HIRING_COMPANY,
        "max_results": None,
        "cursor": None,
    },
    "/v2/search/people": {
        "company": _COMPANY | {"linkedin_url"},
        "people": _PEOPLE,
        "max_results": None,
        "cursor": None,
    },
    "/v2/search/employee-finder": dict.fromkeys(
        (
            "company_linkedin_url",
            "country_code",
            "continent",
            "sales_region",
            "job_level",
            "job_function",
            "min_connections_count",
            "is_recent_hire",
            "max_results",
            "page",
        )
    ),
    "/v2/enrichment/email": {"person_linkedin_url": None},
    "/v2/enrichment/phone": {"person_linkedin_url": None},
}

_REQUIRED = {
    "/v2/search/employee-finder": "company_linkedin_url",
    "/v2/enrichment/email": "person_linkedin_url",
    "/v2/enrichment/phone": "person_linkedin_url",
}


def company(
    name: str,
    *,
    domain: str | None = "",
    industry: str = "Financial Services",
    size: str = "51-200",
    city: str = "New York",
    state: str = "New York",
    country: str = "US",
) -> Json:
    """A company as Blitz's searches return it; its domain from its name unless given (None:
    Blitz knows none)."""
    slug = _slug(name)
    return {
        "linkedin_url": f"https://www.linkedin.com/company/{slug}",
        "linkedin_id": sum(map(ord, slug)),
        "name": name,
        "about": f"{name} builds payments software.",
        "specialties": ["payments"],
        "industry": industry,
        "type": "Privately Held",
        "size": size,
        "employees_on_linkedin": 120,
        "followers": 4_000,
        "founded_year": 2019,
        "hq": {
            "city": city,
            "state": state,
            "country_code": country,
            "country_name": "United States" if country == "US" else country,
            "region": "NORAM" if country == "US" else "EMEA",
            "continent": "North America" if country == "US" else "Europe",
        },
        "domain": slug.replace("-", "") + ".com" if domain == "" else domain,
        "website": f"https://www.{slug.replace('-', '')}.com",
    }


def person(
    name: str,
    title: str,
    at: Json,
    *,
    city: str | None = "Austin",
    state: str | None = "TX",
    country: str = "US",
) -> Json:
    """A person as Blitz's people searches return them, working at the company `at` now."""
    first, _, last = name.partition(" ")
    return {
        "first_name": first,
        "last_name": last,
        "full_name": name,
        "headline": f"{title} at {at['name']}",
        "location": {
            "city": city,
            "state_code": state,
            "country_code": country,
            "continent": "North America" if country == "US" else "Europe",
        },
        "linkedin_url": f"https://www.linkedin.com/in/{_slug(name)}",
        "connections_count": 500,
        "experiences": [
            {
                "company_name": at["name"],
                "job_title": title,
                "company_linkedin_url": at["linkedin_url"],
                "company_domain": at["domain"],
                "job_is_current": True,
            },
            {
                "company_name": "Earlier Co",
                "job_title": "Account Executive",
                "company_linkedin_url": "https://www.linkedin.com/company/earlier-co",
                "company_domain": "earlier.co",
                "job_is_current": False,
            },
        ],
    }


@dataclass(frozen=True)
class Recorded:
    path: str
    body: Json
    key: str | None
    # When it came, in Unix seconds on the engine's clock.
    at: float


@dataclass(frozen=True)
class _Refusal:
    status: int
    message: str
    errors: list[Json]
    retry_after: float | None = None


# What happens to a request scripted ahead: refused, held, or cut off or timed out by this error.
type _Next = _Refusal | Hold | type[httpx.TransportError]


class FakeBlitz(httpx.AsyncBaseTransport):
    def __init__(self, clock: MovableClock) -> None:
        self._clock = clock
        self.requests: list[Recorded] = []
        self.records_remaining = 200_000
        self._companies: list[Json] = []
        self._hiring: list[Json] = []
        self._people: dict[str, list[Json]] = {}
        self._found: dict[str, dict[str, tuple[str, int]]] = {"email": {}, "phone": {}}
        self._next: list[_Next] = []
        self._at: dict[int, _Next] = {}
        self._served = 0

    def client(self) -> Blitz:
        """The engine's Blitz on this fake, with the fake's key."""
        return Blitz(KEY, transport=self)

    def companies(self, *found: Json) -> None:
        """Blitz's company search finds these, in order."""
        self._companies.extend(found)

    def hiring(self, *found: tuple[Json, int]) -> None:
        """Blitz's hiring search finds these companies, each with its open jobs matching."""
        self._hiring.extend({"company": each, "matched_jobs": jobs} for each, jobs in found)

    def employees(self, at: Json, *people: Json) -> None:
        """Blitz's people searches find these people at the company `at`, in order."""
        self._people.setdefault(str(at["linkedin_url"]), []).extend(people)

    def email(self, linkedin_url: str, address: str, *, records: int = 1) -> None:
        """Blitz finds `address` for the profile, counting `records`."""
        self._found["email"][linkedin_url] = (address, records)

    def phone(self, linkedin_url: str, number: str, *, records: int = 1) -> None:
        """Blitz finds `number` for the profile, counting `records`."""
        self._found["phone"][linkedin_url] = (number, records)

    def refuse_next(
        self,
        status: int,
        message: str = "refused",
        *,
        errors: list[Json] | None = None,
        retry_after: float | None = None,
    ) -> None:
        """Answer the next request with `status` and Blitz's `{success: false, message}`, with
        `errors` (each a `field` and its `message`) as a 422 gives them, and a Retry-After header
        of `retry_after` seconds when given."""
        self._next.append(_Refusal(status, message, errors or [], retry_after))

    def hold_next(self, hold: Hold) -> None:
        """Keep the next request waiting at `hold` until the test releases it, then answer it."""
        self._next.append(hold)

    def cut_off_next(self) -> None:
        """Drop the next request's connection before any answer comes back."""
        self._next.append(httpx.RemoteProtocolError)

    def time_out_next(self) -> None:
        """Let the next request go unanswered until it times out."""
        self._next.append(httpx.ReadTimeout)

    def refuse_after(
        self,
        answered: int,
        status: int,
        message: str = "refused",
        *,
        retry_after: float | None = None,
    ) -> None:
        """Answer `answered` more requests as usual, then refuse the next with `status`."""
        refusal = _Refusal(status, message, [], retry_after)
        self._at[len(self.requests) + answered + 1] = refusal

    def hold_after(self, answered: int, hold: Hold) -> None:
        """Answer `answered` more requests as usual, then hold the next at `hold`."""
        self._at[len(self.requests) + answered + 1] = hold

    def bodies(self, path: str) -> list[Json]:
        """The body of each request to `path`, in order."""
        return [request.body for request in self.requests if request.path == path]

    @property
    def looked_up(self) -> list[str]:
        """Each LinkedIn profile asked for an email, in order."""
        return [str(body["person_linkedin_url"]) for body in self.bodies("/v2/enrichment/email")]

    @property
    def phones_looked_up(self) -> list[str]:
        """Each LinkedIn profile asked for a phone, in order."""
        return [str(body["person_linkedin_url"]) for body in self.bodies("/v2/enrichment/phone")]

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(await request.aread() or b"{}")
        key = request.headers.get("x-api-key")
        at = self._clock().timestamp()
        self.requests.append(Recorded(request.url.path, body, key, at))
        if key != KEY:
            return _refusal(401, "Invalid API key")
        upcoming = self._next.pop(0) if self._next else self._at.pop(len(self.requests), None)
        if isinstance(upcoming, _Refusal):
            return _refusal(
                upcoming.status, upcoming.message, upcoming.errors, upcoming.retry_after
            )
        if isinstance(upcoming, Hold):
            await upcoming.reach()
        elif upcoming is not None:
            raise upcoming("Blitz didn't answer.", request=request)
        takes = _TAKES.get(request.url.path)
        if request.method != "POST" or takes is None:
            return _refusal(404, "Not Found")
        path = request.url.path
        if (problem := _unprocessable(body, takes, _REQUIRED.get(path))) is not None:
            return problem
        self._served += 1
        if path in ("/v2/enrichment/email", "/v2/enrichment/phone"):
            return self._lookup(path.rpartition("/")[2], str(body["person_linkedin_url"]))
        if path == "/v2/search/employee-finder":
            return self._employee_page(body)
        return self._search_page(path, body)

    def _search_page(self, path: str, body: Json) -> httpx.Response:
        if path == "/v2/search/companies":
            found = self._companies
        elif path == "/v2/company/tam-by-jobs":
            found = self._hiring
        else:
            named = _company_urls(body) or list(self._people)
            found = [each for url in named for each in self._people.get(url, [])]
        start = int(str(body.get("cursor") or "after-0").removeprefix("after-"))
        page = found[start : start + int(body.get("max_results", 10))]
        more = start + len(page) < len(found)
        return _answer(
            {
                "total_results": len(found),
                "results": page,
                "results_length": len(page),
                "max_results": body.get("max_results", 10),
                "cursor": f"after-{start + len(page)}" if more else None,
            },
            self._usage(len(page)),
        )

    def _employee_page(self, body: Json) -> httpx.Response:
        found = self._people.get(str(body["company_linkedin_url"]), [])
        size, page = int(body.get("max_results", 10)), int(body.get("page", 1))
        shown = found[(page - 1) * size : page * size]
        return _answer(
            {
                "company_linkedin_url": body["company_linkedin_url"],
                "max_results": size,
                "results_length": len(shown),
                "page": page,
                "total_pages": -(-len(found) // size),
                "results": shown,
            },
            self._usage(len(shown)),
        )

    def _lookup(self, what: str, linkedin_url: str) -> httpx.Response:
        found = self._found[what].get(linkedin_url)
        usage = self._usage(found[1] if found else 0)
        if found is None:
            missed: Json = {"found": False, what: None}
            return _answer({**missed, "all_emails": []} if what == "email" else missed, usage)
        if what == "phone":
            return _answer({"found": True, "phone": found[0]}, usage)
        address = found[0]
        return _answer(
            {
                "found": True,
                "email": address,
                "all_emails": [
                    {
                        "email": address,
                        "job_order_in_profile": 1,
                        "company_linkedin_url": "https://www.linkedin.com/company/acme",
                        "email_domain": address.partition("@")[2],
                    }
                ],
            },
            usage,
        )

    def _usage(self, records: int) -> Json:
        self.records_remaining -= records
        return {
            "records_used": records,
            "records_remaining": self.records_remaining,
            "next_reset_at": "2026-11-01T00:00:00.000Z",
            "rate_limit": {"requests_per_second": 10, "remaining_this_second": 9},
            "request_id": f"blitz-request-{self._served}",
        }


def _unprocessable(
    body: Json, takes: Mapping[str, frozenset[str] | None], required: str | None
) -> httpx.Response | None:
    """Blitz's 422 for a body it doesn't take: a required field missing, an unknown field, or
    `max_results` out of range."""
    if required is not None and not isinstance(body.get(required), str):
        return _invalid(required, "Required")
    for field, value in body.items():
        if field not in takes:
            return _invalid(field, "Unknown field.")
        inner = takes[field]
        if inner is not None and isinstance(value, dict):
            unknown = sorted(set(cast(Json, value)) - inner)
            if unknown:
                return _invalid(f"{field}.{unknown[0]}", "Unknown field.")
    most = body.get("max_results", 10)
    if not isinstance(most, int) or not 1 <= most <= 50:
        return _invalid("max_results", "Number must be between 1 and 50.")
    if len(_company_urls(body)) > 50:
        return _invalid("company.linkedin_url", "Array must contain at most 50 element(s).")
    return None


def _company_urls(body: Json) -> list[str]:
    """The companies' LinkedIn pages a people search names."""
    criteria = body.get("company")
    urls = cast(Json, criteria).get("linkedin_url") if isinstance(criteria, dict) else None
    return [str(url) for url in cast(list[object], urls)] if isinstance(urls, list) else []


def _invalid(field: str, message: str) -> httpx.Response:
    return httpx.Response(
        422,
        json={
            "success": False,
            "message": f"Invalid request body. {field}: {message}",
            "errors": [{"field": field, "message": message}],
        },
    )


def _answer(answer: Json, usage: Json) -> httpx.Response:
    return httpx.Response(200, json={**answer, "fair_usage": usage})


def _refusal(
    status: int, message: str, errors: list[Json] | None = None, retry_after: float | None = None
) -> httpx.Response:
    refused: Json = {"success": False, "message": message}
    if errors:
        refused["errors"] = errors
    headers = {"retry-after": f"{retry_after:g}"} if retry_after is not None else {}
    return httpx.Response(status, json=refused, headers=headers)


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
