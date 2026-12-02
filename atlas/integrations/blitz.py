"""BlitzAPI on Esoteria's key, behind Atlas's own lookups (the Stackless approach,
docs/adr/2026-10-15-stackless-uses-blitz-for-data-and-instantly-for-mailboxes.md): companies by
company search (`POST /v2/search/companies`) or by who is hiring (`POST
/v2/company/tam-by-jobs`), people by people search (`POST /v2/search/people`) or the employee
finder (`POST /v2/search/employee-finder`), each a page at a time (`blitz_search` holds what they
ask and answer), and a person's work email (`POST /v2/enrichment/email`) or US phone (`POST
/v2/enrichment/phone`) from their LinkedIn profile.

Each answer says how many records Blitz counted (`fair_usage.records_used`: a search's results,
a lookup's find; a search finding nothing and a miss count none) and its request id, which are
what the rep is charged and the charge's reference. The rep never hears Blitz's name: every
refusal is a `BlitzError` in words about Atlas's data partner. A call cut off, or failing on
Blitz's side, is `unknown`: it may have counted, so it is never charged, and asking again changes
nothing but the cost. Blitz's 429 says how long to wait (`wait`: its Retry-After, or the 60 seconds
Blitz documents); its 402 says the key's record allowance is used up (`used_up`). Neither counted
anything. The key is Esoteria's, one for every Profile: each keeps to its Blitz share, the rate
by `rate_limit` over `Blitz.sent`, its records a month in `approvals.blitz_share`.
"""

import asyncio
from dataclasses import dataclass
from typing import cast

import httpx

from atlas import config
from atlas.integrations.blitz_catalogue import OPERATIONS
from atlas.integrations.blitz_search import (
    PAGE,
    Body,
    Company,
    CompanyFilters,
    Hiring,
    Page,
    PeopleFilters,
    Person,
    companies_of,
    people_of,
)
from atlas.integrations.bounded_http import response as bounded_response
from atlas.integrations.errors import ProviderError, retry_after
from atlas.integrations.limits import Limit, Sent

KEY_NAME = "BLITZ_API_KEY"
BASE_URL = "https://api.blitz-api.ai"
# The provider every charge for a Blitz answer names in the Atlas balance's ledger.
PROVIDER = "blitz"
# The price list's unit for one record Blitz returns (a company, a person, an email or a phone).
RESULT = "blitz_result"
_TIMEOUT = httpx.Timeout(30.0, connect=10.0)
# How long Blitz asks Atlas to wait after a 429 that names no time: "wait at least 60 seconds"
# (docs.blitz-api.ai/guide/reference/appendix).
BUSY_WAIT = 60.0


class BlitzError(Exception):
    """Blitz refused or didn't answer; the message says so for the rep, never naming Blitz.
    `unknown`: it may have counted the call, so it is never charged. `wait`: Blitz is busy (its
    429) and asks Atlas to wait that many seconds before asking again. `used_up`: the key's record
    allowance is used up (its 402)."""

    def __init__(
        self,
        message: str,
        *,
        unknown: bool = False,
        wait: float | None = None,
        used_up: bool = False,
        records: int | None = None,
    ) -> None:
        super().__init__(message)
        self.unknown = unknown
        self.wait = wait
        self.used_up = used_up
        self.records = records


@dataclass(frozen=True)
class Found:
    """What one lookup found: the work email or phone ("" for a miss), the records Blitz counted
    for it, and Blitz's id for the request."""

    value: str
    records: int
    request_id: str | None


class Blitz:
    """Blitz's searches and lookups with the server's key, one for the process: `sent` is when its
    recent requests went, every run's, which Atlas's lookups keep within the Profile's Blitz share
    of the rate (`rate_limit`)."""

    def __init__(self, key: str, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._http = httpx.AsyncClient(
            base_url=BASE_URL, timeout=_TIMEOUT, transport=transport, headers={"x-api-key": key}
        )
        self.sent = Sent()

    async def companies(
        self, filters: CompanyFilters, *, most: int, after: str | None
    ) -> Page[Company]:
        """A page of at most `most` (1 to 50) companies matching, from the page `after` points
        at (None: the first). Raises BlitzError, for filters Blitz refuses too (its 422, which
        counts nothing)."""
        body = _paged({"company": filters.body()}, most, after)
        answer = await self._search("/v2/search/companies", body)
        return _page(answer, companies_of(answer))

    async def hiring(
        self, hiring: Hiring, filters: CompanyFilters, *, most: int, after: str | None
    ) -> Page[Company]:
        """A page of at most `most` (1 to 50) distinct companies posting jobs that match, each
        with how many, from the page `after` points at. `filters` names no funding or revenue,
        which this search can't take. Raises BlitzError."""
        criteria: Body = {"job": hiring.body()}
        if company := filters.hiring_body():
            criteria["company"] = company
        answer = await self._search("/v2/company/tam-by-jobs", _paged(criteria, most, after))
        return _page(answer, companies_of(answer, hiring=True))

    async def people(
        self,
        people: PeopleFilters,
        *,
        at: tuple[str, ...] = (),
        filters: CompanyFilters | None = None,
        most: int,
        after: str | None,
    ) -> Page[Person]:
        """A page of at most `most` (1 to 50) people matching, now working at one of the
        companies `at` (at most 50 LinkedIn pages) or at companies `filters` match, from the
        page `after` points at. Raises BlitzError."""
        company = filters.body() if filters else {}
        if at:
            company["linkedin_url"] = list(at[:PAGE])
        criteria: Body = {}
        if company:
            criteria["company"] = company
        if who := people.body():
            criteria["people"] = who
        answer = await self._search("/v2/search/people", _paged(criteria, most, after))
        return _page(answer, people_of(answer, at=at))

    async def employees(
        self, company_linkedin: str, people: PeopleFilters, *, most: int, page: int
    ) -> Page[Person]:
        """Page `page` (from 1) of at most `most` (1 to 50) people at the one company, by level,
        department, country and recent hires (the employee finder takes no titles); its next is
        the next page's number while this one was full. Raises BlitzError."""
        body: Body = {
            "company_linkedin_url": company_linkedin,
            **people.employee_finder_body(),
            "max_results": most,
            "page": page,
        }
        answer = await self._search("/v2/search/employee-finder", body)
        found = people_of(answer, at=(company_linkedin,))
        pages = answer.get("total_pages")
        more = isinstance(pages, int) and page < pages and len(found) == most
        return _page(answer, found, next_page=str(page + 1) if more else None)

    async def work_email(self, linkedin_url: str) -> Found:
        """The person's work email from their LinkedIn profile. A profile Blitz can't take (its
        422, which runs nothing) is a miss. Raises BlitzError."""
        return await self._look_up("/v2/enrichment/email", "email", linkedin_url)

    async def phone(self, linkedin_url: str) -> Found:
        """The person's mobile or direct phone from their LinkedIn profile; Blitz has US phones
        only, so anyone else is a miss. Raises BlitzError."""
        return await self._look_up("/v2/enrichment/phone", "phone", linkedin_url)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def data(self, name: str, args: Body) -> Body | list[Body]:
        """One allowlisted public operation, with validated inputs and bounded JSON output.

        Raises ValueError before dispatch for unsupported operations/inputs; BlitzError for
        refusals and uncertain responses. Paid result metering is checked by blitz_data.
        """
        operation = OPERATIONS.get(name)
        if operation is None:
            raise ValueError("Choose an available Atlas data operation.")
        operation.validate(args)
        try:
            return await self._request(operation.method, operation.path, args)
        except _Unprocessable as refused:
            raise BlitzError(refused.said) from None

    async def _look_up(self, path: str, field: str, linkedin_url: str) -> Found:
        try:
            answer = await self._post(path, {"person_linkedin_url": linkedin_url})
        except _Unprocessable:
            return Found("", 0, None)
        value = answer.get(field)
        found = answer.get("found") is True and isinstance(value, str) and bool(value.strip())
        records, request_id = _usage(answer, int(found))
        return Found(str(value).strip() if found else "", records, request_id)

    async def _search(self, path: str, body: Body) -> Body:
        try:
            return await self._post(path, body)
        except _Unprocessable as refused:
            raise BlitzError(refused.said) from None

    async def _post(self, path: str, body: Body) -> Body:
        """Blitz's answer. Raises _Unprocessable for a 422 (the input refused, nothing run or
        counted), BlitzError for any other refusal or no answer."""
        answer = await self._request("POST", path, body)
        if not isinstance(answer, dict):
            raise BlitzError(_NO_ANSWER, unknown=True)
        return answer

    async def _request(self, method: str, path: str, body: Body) -> Body | list[Body]:
        try:
            async with asyncio.timeout(40):
                request = (
                    self._http.build_request(method, path, params=body)
                    if method == "GET"
                    else self._http.build_request(method, path, json=body)
                )
                response = await bounded_response(self._http, request)
        except (httpx.HTTPError, TimeoutError, ProviderError):
            raise BlitzError(_NO_ANSWER, unknown=True) from None
        if response.status_code == 422:
            raise _Unprocessable(_unprocessable(response))
        if response.status_code == 429:
            asked = retry_after(response)
            raise BlitzError(_BUSY, wait=asked if asked is not None and asked > 0 else BUSY_WAIT)
        if response.status_code == 402:
            raise BlitzError(_USED_UP, used_up=True)
        if response.status_code != 200:
            raise BlitzError(
                _REFUSALS.get(response.status_code, _NO_ANSWER),
                unknown=response.status_code >= 500,
            )
        try:
            answer: object = response.json()
        except ValueError:
            raise BlitzError(_NO_ANSWER, unknown=True) from None
        if isinstance(answer, dict):
            return cast(Body, answer)
        if isinstance(answer, list) and all(
            isinstance(each, dict) for each in cast(list[object], answer)
        ):
            return cast(list[Body], answer)
        raise BlitzError(_NO_ANSWER, unknown=True)


class _Unprocessable(Exception):
    """Blitz's 422: it took nothing of the request, so ran and counted nothing."""

    def __init__(self, said: str) -> None:
        super().__init__(said)
        self.said = said


def _unprocessable(response: httpx.Response) -> str:
    """A 422's fields and what was wrong with each, for the model to fix its search; never more
    than a few lines, and never Blitz's own name."""
    try:
        answer: object = response.json()
    except ValueError:
        answer = {}
    errors = cast(Body, answer).get("errors") if isinstance(answer, dict) else None
    listed = cast(list[object], errors) if isinstance(errors, list) else []
    problems = [
        f"{each.get('field')}: {str(each.get('message'))[:200]}"
        for each in (cast(Body, one) for one in listed[:3] if isinstance(one, dict))
    ]
    said = "; ".join(problems).rstrip(".")
    if not said or "blitz" in said.lower():
        said = "one of its filters isn't one Atlas's data partner knows"
    return f"The search wasn't taken, so nothing was charged: {said}."


def _paged(criteria: Body, most: int, after: str | None) -> Body:
    body: Body = {**criteria, "max_results": most}
    if after is not None:
        body["cursor"] = after
    return body


def _page[T](answer: Body, found: list[T], *, next_page: str | None = None) -> Page[T]:
    after = answer.get("cursor")
    records, request_id = _usage(answer, len(found))
    following = after if isinstance(after, str) and after and found else next_page
    return Page(found, following, records, request_id)


def _usage(answer: Body, found: int) -> tuple[int, str | None]:
    """The records Blitz counted for an answer (what it found, when it doesn't say), and its
    request id."""
    usage = answer.get("fair_usage")
    usage = cast(Body, usage) if isinstance(usage, dict) else {}
    records = usage.get("records_used")
    counted = (
        records
        if isinstance(records, int) and not isinstance(records, bool) and records >= 0
        else found
    )
    request_id = usage.get("request_id")
    return counted, request_id if isinstance(request_id, str) else None


_NO_ANSWER = (
    "Atlas's data partner didn't answer for this lookup, so nothing was charged for it. Try"
    " again in a moment."
)
_OFF = "Atlas's own lookups are switched off on this server just now, so nothing was charged."
_BUSY = "Atlas's data partner is busy just now. Try again in a minute; nothing was charged."
_USED_UP = (
    "Atlas's data allowance is used up for now, so its lookups are paused for an hour and nothing"
    " more was charged."
)
_REFUSALS = {401: _OFF, 404: _OFF}


def blitz_from_config() -> Blitz | None:
    """Blitz with the server's key; None without one."""
    key = config.secret(KEY_NAME)
    return Blitz(key) if key else None


def rate_limit(share: config.BlitzShare) -> Limit:
    """The Profile's Blitz share of the rate as a limit on all its requests, whichever endpoint
    (Blitz counts each endpoint's; counting them together never passes any): whole requests a
    second, or one each so many seconds for a share under one a second."""
    a_second = share.requests_a_second
    return Limit(max(int(a_second), 1), max(1.0, 1 / a_second))


def lookups_configured() -> bool:
    """Whether Atlas's own lookups are offered: the server holds the Blitz key, the price list
    prices a Blitz result, and the operator has given this Profile its Blitz share."""
    if config.secret(KEY_NAME) is None or config.blitz_share() is None:
        return False
    prices = config.price_list()
    return prices is not None and prices.has(RESULT)
