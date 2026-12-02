"""What the Atlas data tests share (tests/api/test_ws_atlas_data_*.py): the partner's fake, a
chat that quotes and buys, and the lists and answers a purchase keeps."""

import json
from typing import Any

import httpx
import pytest

from atlas.integrations.blitz import KEY_NAME
from tests.api.rpc import Rpc
from tests.api.sales_quotes import output_of, price_list, propose
from tests.api.slack_cards import decide
from tests.api.tool_runs import run_tool
from tests.fakes.clock import MovableClock
from tests.fakes.fake_blitz import KEY, FakeBlitz, company, person
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

type Json = dict[str, Any]
COMPANY = "https://www.linkedin.com/company/acme"
PERSON = "https://www.linkedin.com/in/alice"
AT_COMPANY = {"company_linkedin_url": COMPANY}
AT_PERSON = {"person_linkedin_url": PERSON}
CASES: list[tuple[str, str, str, Json]] = [
    (
        "FindPartnerPeople",
        "/v2/search/people",
        "people",
        {"people": {"job_title": {"include": ["Sales"]}}, "max_results": 2},
    ),
    (
        "FindPartnerEmployees",
        "/v2/search/employee-finder",
        "people",
        {**AT_COMPANY, "max_results": 2},
    ),
    (
        "FindPartnerDecisionMaker",
        "/v2/search/waterfall-icp-keyword",
        "people",
        {**AT_COMPANY, "cascade": [{"include_title": ["VP Sales"]}], "max_results": 2},
    ),
    ("FindPartnerCompanies", "/v2/search/companies", "companies", {"max_results": 2}),
    ("FindPartnerHiringCompanies", "/v2/company/tam-by-jobs", "companies", {"max_results": 2}),
    ("FindPartnerCompaniesByPeople", "/v2/company/tam-by-people", "companies", {"max_results": 2}),
    ("FindPartnerJobs", "/v2/jobs/search", "jobs", {"max_results": 2}),
    ("ListPartnerCompanyJobs", "/v2/jobs/company", "jobs", {**AT_COMPANY, "max_results": 2}),
    ("ReadPartnerPerson", "/v2/enrichment/person", "enrichment", AT_PERSON),
    ("GetPartnerWorkEmail", "/v2/enrichment/email", "work_emails", AT_PERSON),
    ("GetPartnerPhone", "/v2/enrichment/phone", "phones", AT_PERSON),
    (
        "FindPartnerPersonByEmail",
        "/v2/enrichment/email-to-person",
        "enrichment",
        {"email": "alice@acme.com"},
    ),
    (
        "FindPartnerPersonByPhone",
        "/v2/enrichment/phone-to-person",
        "enrichment",
        {"phone": "+12025550123"},
    ),
    ("ReadPartnerCompany", "/v2/enrichment/company", "enrichment", AT_COMPANY),
    (
        "GetPartnerCompanyLinkedIn",
        "/v2/enrichment/domain-to-linkedin",
        "enrichment",
        {"domain": "acme.com"},
    ),
    ("GetPartnerCompanyDomain", "/v2/enrichment/linkedin-to-domain", "enrichment", AT_COMPANY),
    (
        "GetPartnerEmployeeCountries",
        "/v2/enrichment/company-distribution-by-country",
        "enrichment",
        AT_COMPANY,
    ),
    (
        "GetPartnerEmployeeDepartments",
        "/v2/enrichment/company-distribution-by-department",
        "enrichment",
        AT_COMPANY,
    ),
]


class DataBlitz(FakeBlitz):
    def __init__(self, clock: MovableClock) -> None:
        super().__init__(clock)
        self.calls: list[tuple[str, str, Json]] = []
        self.answer: object | None = None
        self.status = 200

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        args = (
            dict(request.url.params)
            if request.method == "GET"
            else json.loads(await request.aread())
        )
        self.calls.append((request.method, request.url.path, args))
        assert request.headers.get("x-api-key") == KEY
        if self.status != 200:
            return httpx.Response(self.status, json={"message": "Unavailable"})
        if self.answer is not None:
            return httpx.Response(200, json=self.answer)
        path = request.url.path
        profile = person("Alice Smith", "VP Sales", company("Acme"))
        if path == "/v2/account/key-info":
            return httpx.Response(
                200,
                json={
                    "valid": True,
                    "id": "shared-account",
                    "records_remaining": 999999,
                    "active_plans": [{"name": "Shared plan"}],
                    "allowed_apis": ["/search/people"],
                },
            )
        if path == "/changelog":
            return httpx.Response(200, json=[{"date": "2026-10-16", "title": "Update"}])
        if path == "/v2/utils/current-date":
            result: Json = {"datetime": "2026-10-16T12:00:00Z", "timezone": "UTC"}
            records = 0
        elif "max_results" in args:
            value: Json = profile if path.startswith("/v2/search/") else company("Acme")
            if "waterfall" in path:
                value = {"icp": 1, "ranking": 1, "person": profile}
            if "/tam-by-" in path:
                value = {"company": company("Acme"), "matched_people": 1, "matched_jobs": 1}
            if "/jobs/" in path:
                value = {"title": "Sales Manager", "url": "https://example.com/job"}
            result = {"results": [value], "cursor": "next-page", "total_pages": 3, "page": 1}
            records = 1
        else:
            result = {
                "found": True,
                "person": profile,
                "company": company("Acme"),
                "email": "alice@acme.com",
                "phone": "+12025550123",
                "company_linkedin_url": COMPANY,
                "email_domain": "acme.com",
                "distribution": [{"country": "US", "count": 100}],
            }
            records = 1
        return httpx.Response(
            200,
            json={
                **result,
                "fair_usage": {
                    "records_used": records,
                    "request_id": "request-1",
                    "records_remaining": 999999,
                },
            },
        )


@pytest.fixture
def fake_blitz(clock: MovableClock) -> DataBlitz:
    return DataBlitz(clock)


@pytest.fixture(autouse=True)
def configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(KEY_NAME, KEY)
    price_list()


def paid(fake: FakeOpenAI, rpc: Rpc, step: str, *calls: ToolCall, most: int = 2) -> str:
    session_id, card = propose(
        fake,
        rpc,
        {"who": "Requested data", "lines": [{"step": step, "most": most}]},
        "Find the requested data using Atlas",
    )
    for call in calls:
        fake.reply(call)
    fake.reply("Done.")
    decide(rpc, card, "approve")
    rpc.events_until_complete(session_id=session_id)
    return session_id


def operation_rows(enrichment: bool) -> list[Any]:
    """The paid operations as a test's rows, each named by its operation: the enrichments (a
    person, a company, an email or phone looked up), or the searches."""
    return [
        pytest.param(*case, id=case[0])
        for case in CASES
        if ("/enrichment/" in case[1]) == enrichment
    ]


def paid_operation(
    name: str,
    path: str,
    step: str,
    args: Json,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_blitz: DataBlitz,
) -> None:
    """One paid operation, bought in a chat: it calls its exact endpoint once, is charged its
    quote, and its answer reads back without a second call."""
    paid(
        fake_openai,
        rpc,
        step,
        ToolCall(
            "CallDynamicTool",
            {"namespace": "atlas-data", "toolName": name, "arguments": args},
            call_id="data",
        ),
    )
    answer = output_of(fake_openai, "data")
    assert "error" not in answer, answer
    assert fake_blitz.calls == [("POST", path, args)]
    assert answer["charged_micro_usd"] == 1000
    read = run_tool(
        fake_openai, rpc, "ReadPartnerResult", {"result_id": answer["result_id"], "limit": 20000}
    ).result
    assert "request-1" in read["content"]
    assert "999999" not in read["content"]
    assert len(fake_blitz.calls) == 1
