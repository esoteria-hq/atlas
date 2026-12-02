"""Atlas finds companies and people itself, inside a Sales quote: the quote prices Find companies,
Find people, Find work emails and (when asked) Find phones lines, with Research and writing free;
after Pay and start Atlas searches companies (by industry, size, place, funding, keywords, or who
is hiring), finds the right people at them by title, level and department, gets their work emails
and US phones, each search and lookup charged the records found and an empty one nothing; the
people land on a prospect list as Apollo's do; the receipt shows found of quoted for every line."""

import json
from contextlib import closing

import pytest

from atlas import paths
from atlas.integrations.blitz import KEY_NAME
from atlas.store.db import connect
from atlas.store.left_out import leave_out
from tests.api.rpc import Rpc
from tests.api.sales_quotes import GRANT, Json, output_of, price_list, propose, receipt_update
from tests.api.slack_cards import decide
from tests.api.tool_runs import permitted_capabilities, run_tool
from tests.fakes.fake_blitz import KEY, FakeBlitz, company, person
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation

ASK = "Find heads of sales at US Series A fintechs and email them"
LOOKUPS = {
    "ProposeSalesQuote",
    "FindProspectCompanies",
    "FindProspects",
    "FindProspectEmails",
    "FindProspectPhones",
}
PLAN: Json = {
    "who": "Heads of sales at US Series A fintechs",
    "lines": [
        {"step": "companies", "most": 100},
        {"step": "people", "most": 200},
        {"step": "work_emails", "most": 200},
        {"step": "phones", "most": 50},
        {"step": "research_and_writing", "most": 200},
    ],
}

FINTECHS = [company(f"Fintech {n}") for n in range(1, 61)]
US_SERIES_A_FINTECHS: Json = {
    "name": "US Series A fintechs",
    "industries": ["Financial Services"],
    "keywords": ["fintech", "payments"],
    "funding_stages": ["Series A"],
    "hq_countries": ["US"],
    "employees_min": 11,
    "employees_max": 200,
}

FIND_COMPANIES = ToolCall(
    "FindProspectCompanies", {**US_SERIES_A_FINTECHS, "most": 60}, call_id="c"
)
HEADS_OF_SALES: Json = {
    "name": "Heads of sales",
    "companies": "US Series A fintechs",
    "titles": ["Head of Sales", "VP Sales"],
    "levels": ["VP", "Director"],
    "departments": ["Sales & Business Development"],
}


@pytest.fixture(autouse=True)
def switched_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """The server holds Esoteria's Blitz key and its price list."""
    monkeypatch.setenv(KEY_NAME, KEY)
    price_list()


def test_the_quote_prices_each_step_and_research_and_writing_is_free(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    _, card = propose(fake_openai, rpc, PLAN, ASK)

    quote = card["quote"]
    assert [
        (line["what"], line["most"], line["price_each_micro_usd"], line["most_cost_micro_usd"])
        for line in quote["lines"]
    ] == [
        ("Find companies", 100, 1_000, 100_000),
        ("Find people", 200, 1_000, 200_000),
        ("Find work emails", 200, 1_000, 200_000),
        ("Find phones", 50, 1_000, 50_000),
        ("Research and writing", 200, 0, 0),
    ]
    assert (quote["maximum_micro_usd"], quote["set_aside_micro_usd"]) == (550_000, 550_000)
    assert quote["left_after_micro_usd"] == GRANT - 550_000
    assert output_of(fake_openai, "call-quote") == {
        "card": f"“{card['summary']}” is now a card in the chat (id: {card['id']}).",
        "approval_id": card["id"],
        "quoted": "finding up to 100 companies at $0.001 each; finding up to 200 people at $0.001"
        " each; finding work emails for up to 200 people at $0.001 each; finding US phones for up"
        " to 50 people at $0.001 each; researching and writing to up to 200 people, free, up to"
        " $0.55.",
        "message": "Prepared a Quote card. It waits for your Pay and start.",
        "after_payment": "Once the user pays, this task carries on by itself: find the companies"
        " with FindProspectCompanies, the people with"
        " FindProspects, the emails with FindProspectEmails and the phones with"
        " FindProspectPhones.",
    }
    assert fake_blitz.requests == []


def test_research_and_writing_alone_is_free_so_there_is_nothing_to_quote(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    rpc.settle_review_turns()
    free = {"who": "Them", "lines": [{"step": "research_and_writing", "most": 20}]}
    fake_openai.reply(ToolCall("ProposeSalesQuote", free, call_id="call-quote"))
    fake_openai.reply("Research and writing is free.")

    rpc.submit(rpc.call("session.create")["session_id"], ASK)

    assert output_of(fake_openai, "call-quote") == {
        "error": "Research and writing is free, so it needs no quote: quote the steps Atlas looks"
        " up."
    }
    assert rpc.call("approval.list")["cards"] == []


def paid(fake_openai: FakeOpenAI, rpc: Rpc, *calls: ToolCall, plan: Json = PLAN) -> str:
    """The rep asks, Atlas quotes `plan`, the rep presses Pay and start and the task carries on
    making `calls`; the Quote card's id once the task has replied."""
    session_id, card = propose(fake_openai, rpc, plan, ASK)
    for call in calls:
        fake_openai.reply(call)
    fake_openai.reply("Done.")
    decide(rpc, card, "approve")
    rpc.events_until_complete(session_id=session_id)
    return str(card["id"])


def charges(rpc: Rpc) -> list[int]:
    """Each charge on the Atlas balance, oldest first."""
    entries = rpc.call("balance.read")["entries"]
    return [e["amount_micro_usd"] for e in reversed(entries) if e["kind"] == "charge"]


def test_atlas_searches_companies_a_page_at_a_time_charged_the_records_found(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    fake_blitz.companies(*FINTECHS)
    find = {**US_SERIES_A_FINTECHS, "most": 60}

    paid(fake_openai, rpc, ToolCall("FindProspectCompanies", find, call_id="companies"))

    criteria = {
        "industry": {"include": ["Financial Services"]},
        "keywords": {"include": ["fintech", "payments"]},
        "employee_count": {"min": 11, "max": 200},
        "last_funding_type": {"include": ["Series A"]},
        "hq": {"country_code": ["US"]},
    }
    assert fake_blitz.bodies("/v2/search/companies") == [
        {"company": criteria, "max_results": 50},
        {"company": criteria, "max_results": 10, "cursor": "after-50"},
    ]
    found = output_of(fake_openai, "companies")
    assert (found["found"], found["charged_micro_usd"]) == (60, 60_000)
    assert found["company_list"] == "US Series A fintechs"
    assert found["rows"][0] == {
        "row": 1,
        "name": "Fintech 1",
        "website": "fintech1.com",
        "linkedin": "https://www.linkedin.com/company/fintech-1",
        "industry": "Financial Services",
        "size": "51-200",
        "place": "New York, New York, United States",
    }
    assert found["message"] == (
        "Found 60 companies, $0.06 from the Sales quote, and kept them as the company list"
        " “US Series A fintechs”: find the people at them with FindProspects."
    )
    assert charges(rpc) == [50_000, 10_000]


def test_a_search_that_finds_nothing_is_free(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    paid(fake_openai, rpc, ToolCall("FindProspectCompanies", US_SERIES_A_FINTECHS, call_id="none"))

    found = output_of(fake_openai, "none")
    assert (found["found"], found["charged_micro_usd"]) == (0, 0)
    assert found["message"] == (
        "Found no companies matching, so nothing was charged. Widen the search: fewer filters,"
        " a wider place or size, or other keywords."
    )
    assert charges(rpc) == []


def test_atlas_finds_companies_by_who_is_hiring_for_which_jobs(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    fake_blitz.hiring((FINTECHS[0], 3), (FINTECHS[1], 1))
    hiring = {
        "name": "Fintechs hiring sales",
        "industries": ["Financial Services"],
        "hq_countries": ["US"],
        "sizes": ["11-50", "51-200"],
        "hiring_for": ["Account Executive", "[Head of Sales]"],
        "hiring_within_days": 30,
    }

    paid(fake_openai, rpc, ToolCall("FindProspectCompanies", hiring, call_id="hiring"))

    assert fake_blitz.bodies("/v2/company/tam-by-jobs") == [
        {
            "job": {
                "title": {"include": ["Account Executive", "[Head of Sales]"]},
                "date_posted": {"last_days": 30},
            },
            "company": {
                "industry": {"include": ["Financial Services"]},
                "size": {"include": ["11-50", "51-200"]},
                "hq": {"country_code": {"include": ["US"]}},
            },
            "max_results": 50,
        }
    ]
    found = output_of(fake_openai, "hiring")
    assert [(row["name"], row["hiring"]) for row in found["rows"]] == [
        ("Fintech 1", 3),
        ("Fintech 2", 1),
    ]
    assert charges(rpc) == [2_000]


def test_a_hiring_search_takes_no_funding_and_asks_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    both = {**US_SERIES_A_FINTECHS, "hiring_for": ["Account Executive"]}

    paid(fake_openai, rpc, ToolCall("FindProspectCompanies", both, call_id="both"))

    assert output_of(fake_openai, "both") == {
        "error": "A search by who is hiring can't also filter by funding or revenue: search"
        " without one of them."
    }
    assert fake_blitz.requests == []


def staffed(fake_blitz: FakeBlitz) -> None:
    """Blitz finds the 60 fintechs, a head of sales at each and a sales VP at the first two."""
    fake_blitz.companies(*FINTECHS)
    for n, each in enumerate(FINTECHS, 1):
        fake_blitz.employees(each, person(f"Seller Number{n}", "Head of Sales", each))
    for n, each in enumerate(FINTECHS[:2], 1):
        fake_blitz.employees(each, person(f"Vee Pee{n}", "VP Sales", each, city=None, state=None))


def test_atlas_finds_the_people_at_the_companies_and_keeps_them_as_a_prospect_list(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    staffed(fake_blitz)
    find = ToolCall("FindProspects", {**HEADS_OF_SALES, "most": 200}, call_id="people")
    read = ToolCall("ReadProspectList", {"list": "Heads of sales"}, call_id="list")

    paid(fake_openai, rpc, FIND_COMPANIES, find, read)

    first, rest = (
        [c["linkedin_url"] for c in FINTECHS[:50]],
        [c["linkedin_url"] for c in FINTECHS[50:]],
    )
    people = {
        "job_title": {"include": ["Head of Sales", "VP Sales"]},
        "job_level": ["VP", "Director"],
        "job_function": ["Sales & Business Development"],
    }
    assert fake_blitz.bodies("/v2/search/people") == [
        {"company": {"linkedin_url": first}, "people": people, "max_results": 50},
        {
            "company": {"linkedin_url": first},
            "people": people,
            "max_results": 50,
            "cursor": "after-50",
        },
        {"company": {"linkedin_url": rest}, "people": people, "max_results": 50},
    ]
    found = output_of(fake_openai, "people")
    assert (found["found"], found["charged_micro_usd"], found["left_out"]) == (62, 62_000, 0)
    assert found["rows"][0] == {
        "row": 1,
        "name": "Seller Number1",
        "title": "Head of Sales",
        "company": "Fintech 1",
        "website": "fintech1.com",
        "place": "Austin, TX, US",
        "linkedin": "https://www.linkedin.com/in/seller-number1",
    }
    assert found["message"] == (
        "Found 62 people, $0.062 from the Sales quote, and kept them as the list “Heads of"
        " sales”. Find their work emails with FindProspectEmails."
    )
    listed = output_of(fake_openai, "list")
    assert (listed["list"], listed["source"], listed["size"]) == ("Heads of sales", "atlas", 62)
    assert charges(rpc)[2:] == [50_000, 2_000, 10_000]


def test_with_a_most_per_company_atlas_asks_the_employee_finder_at_each_company(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    staffed(fake_blitz)
    leaders = {
        "name": "Sales leaders",
        "companies": "US Series A fintechs",
        "per_company": 2,
        "levels": ["VP"],
        "departments": ["Sales & Business Development"],
        "person_countries": ["us"],
        "most": 5,
    }

    paid(fake_openai, rpc, FIND_COMPANIES, ToolCall("FindProspects", leaders, call_id="p"))

    assert fake_blitz.bodies("/v2/search/employee-finder") == [
        {
            "company_linkedin_url": each["linkedin_url"],
            "job_level": ["VP"],
            "job_function": ["Sales & Business Development"],
            "country_code": ["US"],
            "max_results": most,
            "page": 1,
        }
        for each, most in zip(FINTECHS[:3], (2, 2, 1), strict=True)
    ]
    found = output_of(fake_openai, "p")
    assert [row["name"] for row in found["rows"]] == [
        "Seller Number1",
        "Vee Pee1",
        "Seller Number2",
        "Vee Pee2",
        "Seller Number3",
    ]
    assert found["rows"][1]["place"] == "US"


def test_atlas_finds_people_at_companies_its_filters_match_without_a_company_list(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    staffed(fake_blitz)
    anywhere = {
        "name": "New fintech sales heads",
        "titles": ["[Head of Sales]"],
        "industries": ["Financial Services"],
        "funding_stages": ["Series A"],
        "hq_countries": ["US"],
        "recent_hires": True,
        "most": 5,
    }

    paid(fake_openai, rpc, ToolCall("FindProspects", anywhere, call_id="p"))

    assert fake_blitz.bodies("/v2/search/people") == [
        {
            "company": {
                "industry": {"include": ["Financial Services"]},
                "last_funding_type": {"include": ["Series A"]},
                "hq": {"country_code": ["US"]},
            },
            "people": {"job_title": {"include": ["[Head of Sales]"]}, "is_recent_hire": True},
            "max_results": 5,
        }
    ]
    assert output_of(fake_openai, "p")["found"] == 5
    assert charges(rpc) == [5_000]


def test_atlas_finds_phones_for_people_in_the_us_only_and_a_miss_is_free(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    abroad = person(
        "Gemma Brit", "Head of Sales", FINTECHS[0], city="London", state=None, country="GB"
    )
    fake_blitz.employees(FINTECHS[0], abroad)
    staffed(fake_blitz)
    seller, vp = (f"https://www.linkedin.com/in/{slug}" for slug in ("seller-number1", "vee-pee1"))
    fake_blitz.phone(seller, "+1 415 555 0101")
    fake_blitz.phone(vp, "+1 415 555 0102", records=2)
    people = {"name": "Sales heads", "titles": ["Head of Sales"], "most": 4}
    phones = {"list": "Sales heads"}

    paid(
        fake_openai,
        rpc,
        ToolCall("FindProspects", people, call_id="people"),
        ToolCall("FindProspectPhones", phones, call_id="phones"),
    )

    assert fake_blitz.bodies("/v2/enrichment/phone") == [
        {"person_linkedin_url": url}
        for url in (seller, vp, "https://www.linkedin.com/in/seller-number2")
    ]
    found = output_of(fake_openai, "phones")
    assert (found["looked_up"], found["found"], found["not_found"]) == (3, 2, 1)
    assert (found["charged_micro_usd"], found["outside_the_us"]) == (3_000, 1)
    assert [(row["name"], row.get("phone"), row.get("phone_status")) for row in found["rows"]] == [
        ("Gemma Brit", None, None),
        ("Seller Number1", "+1 415 555 0101", "from_atlas_data_partner"),
        ("Vee Pee1", "+1 415 555 0102", "from_atlas_data_partner"),
        ("Seller Number2", None, "not_found"),
    ]
    assert found["message"] == (
        "Looked up 3 people: found 2 phones, $0.003 from the Sales quote; 1 not found, free."
        " They're on the list “Sales heads”. 1 isn't in the US, where Atlas finds phones, so"
        " wasn't looked up."
    )
    assert charges(rpc)[1:] == [1_000, 2_000]


def test_the_receipt_shows_found_of_quoted_for_every_line(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    staffed(fake_blitz)
    for n in range(1, 61):
        url = f"https://www.linkedin.com/in/seller-number{n}"
        if n % 3:
            fake_blitz.email(url, f"seller{n}@fintech{n}.com")
        if n <= 10:
            fake_blitz.phone(url, f"+1 415 555 01{n:02}")

    card_id = paid(
        fake_openai,
        rpc,
        FIND_COMPANIES,
        ToolCall("FindProspects", HEADS_OF_SALES, call_id="people"),
        ToolCall("FindProspectEmails", {"list": "Heads of sales"}, call_id="emails"),
        ToolCall("FindProspectPhones", {"list": "Heads of sales"}, call_id="phones"),
    )
    settled = receipt_update(rpc, card_id)

    assert [
        (line["what"], line["found"], line["quoted"], line["not_found"], line["charged_micro_usd"])
        for line in settled["quote"]["receipt"]["lines"]
    ] == [
        ("Find companies", 60, 100, 0, 60_000),
        ("Find people", 62, 200, 0, 62_000),
        ("Find work emails", 40, 200, 22, 40_000),
        ("Find phones", 10, 50, 40, 10_000),
    ]
    receipt = settled["quote"]["receipt"]
    assert (receipt["charged_micro_usd"], receipt["returned_micro_usd"]) == (170_000, 380_000)
    assert receipt["balance_micro_usd"] == GRANT - 170_000
    assert "12 more are past what the quote covers" in output_of(fake_openai, "phones")["message"]


@pytest.mark.parametrize(
    ("tool", "arguments", "doing"),
    [
        ("FindProspectCompanies", US_SERIES_A_FINTECHS, "finding companies"),
        ("FindProspects", {"name": "Heads", "titles": ["Head of Sales"]}, "finding people"),
        ("FindProspectPhones", {"list": "Heads"}, "finding phones"),
    ],
)
def test_each_lookup_is_refused_without_an_accepted_quote_and_asks_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz, tool: str, arguments: Json, doing: str
) -> None:
    rpc.settle_review_turns()
    fake_openai.reply(ToolCall(tool, arguments, call_id="find"))
    fake_openai.reply("I need a quote first.")

    rpc.submit(rpc.call("session.create")["session_id"], ASK)

    assert output_of(fake_openai, "find") == {
        "error": f"No accepted Sales quote covers {doing} in this task. Propose one with"
        " ProposeSalesQuote; the lookups start once the user presses Pay and start."
    }
    assert fake_blitz.requests == []


def test_a_quote_covers_only_its_own_lines(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    emails_only = {"who": "Them", "lines": [{"step": "work_emails", "most": 5}]}

    paid(
        fake_openai,
        rpc,
        ToolCall("FindProspectCompanies", US_SERIES_A_FINTECHS, call_id="companies"),
        plan=emails_only,
    )

    assert output_of(fake_openai, "companies")["error"].startswith(
        "No accepted Sales quote covers finding companies in this task."
    )
    assert fake_blitz.requests == []


def test_a_refusal_mid_search_keeps_what_was_found_and_charges_nothing_more(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    fake_blitz.companies(*FINTECHS)
    fake_blitz.companies(*FINTECHS)

    find = {**US_SERIES_A_FINTECHS, "most": 100}
    fake_blitz.refuse_after(1, 402, "Fair Use limit reached. Upgrade your plan at app.blitz-api.ai")

    paid(fake_openai, rpc, ToolCall("FindProspectCompanies", find, call_id="companies"))

    found = output_of(fake_openai, "companies")
    assert (found["found"], found["charged_micro_usd"]) == (50, 50_000)
    assert found["message"].endswith(
        "It stopped early: Atlas's data allowance is used up for now, so its lookups are paused"
        " for an hour and nothing more was charged."
    )
    assert charges(rpc) == [50_000]


def test_filters_atlas_s_data_partner_refuses_are_named_for_the_model_and_cost_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    wrong = {"field": "company.industry.include[0]", "message": 'Invalid value "Fintech".'}
    fake_blitz.refuse_next(422, "Invalid request body.", errors=[wrong])
    find = {**US_SERIES_A_FINTECHS, "industries": ["Fintech"]}

    paid(fake_openai, rpc, ToolCall("FindProspectCompanies", find, call_id="companies"))

    assert output_of(fake_openai, "companies") == {
        "error": "The search wasn't taken, so nothing was charged: company.industry.include[0]:"
        ' Invalid value "Fintech".'
    }
    assert charges(rpc) == []


def test_people_the_rep_left_out_are_found_but_never_kept_or_looked_up(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    staffed(fake_blitz)
    with closing(connect()) as database:
        leave_out(database, name="Seller Number1", company="Fintech 1", now=1.0)

    paid(
        fake_openai,
        rpc,
        ToolCall("FindProspects", {"name": "Heads", "titles": ["Head"], "most": 3}, call_id="p"),
        ToolCall("FindProspectEmails", {"list": "Heads"}, call_id="emails"),
    )

    found = output_of(fake_openai, "p")
    assert (found["found"], found["left_out"], found["charged_micro_usd"]) == (3, 1, 3_000)
    assert "1 of them is someone the user left out, so wasn't kept." in found["message"]
    assert "https://www.linkedin.com/in/seller-number1" not in fake_blitz.looked_up
    assert len(fake_blitz.looked_up) == 2


def test_campaign_preparation_reads_the_people_atlas_found_as_it_reads_apollo_s(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    staffed(fake_blitz)
    fake_blitz.email("https://www.linkedin.com/in/seller-number1", "seller1@fintech1.com")
    people = {"name": "Heads", "titles": ["Head of Sales"], "most": 2}
    paid(
        fake_openai,
        rpc,
        ToolCall("FindProspects", people, call_id="people"),
        ToolCall("FindProspectEmails", {"list": "Heads"}, call_id="emails"),
    )
    list_id = output_of(fake_openai, "emails")["list_id"]

    plan = {
        "name": "Fintech heads of sales",
        "mode": "draft",
        "audience": "Heads of sales at US Series A fintechs",
        "desired_count": 2,
        "prospect_list_id": list_id,
        "requirements": ["prospecting", "email", "draft"],
    }
    made = run_tool(fake_openai, rpc, "UpdateCampaign", {"action": "create", "plan": plan})
    progress = run_tool(
        fake_openai, rpc, "ReadCampaign", {"campaign_id": made.result["campaign"]["id"]}
    )

    [seller, vp] = progress.result["people"]
    assert (seller["name"], seller["email"]) == ("Seller Number1", "seller1@fintech1.com")
    assert seller["requirements"]["prospecting"]["status"] == "completed"
    assert seller["requirements"]["email"]["status"] == "completed"
    assert vp["requirements"]["email"]["status"] == "pending"


def test_atlas_s_supplier_is_never_named_to_the_rep_or_the_model(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    staffed(fake_blitz)
    fake_blitz.phone("https://www.linkedin.com/in/seller-number1", "+1 415 555 0101")
    card_id = paid(
        fake_openai,
        rpc,
        FIND_COMPANIES,
        ToolCall("FindProspects", {**HEADS_OF_SALES, "per_company": 1}, call_id="people"),
        ToolCall("FindProspectPhones", {"list": "Heads of sales"}, call_id="phones"),
    )
    settled = receipt_update(rpc, card_id)

    shown = json.dumps([settled, rpc.call("approval.list"), rpc.call("balance.read")])
    told = json.dumps([conversation(r) for r in fake_openai.requests])
    assert "blitz" not in (shown + told).lower()


@pytest.mark.parametrize("missing", ["key", "price list"])
def test_chat_offers_none_of_the_lookups_until_the_server_has_the_key_and_the_price_list(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    if missing == "key":
        monkeypatch.delenv(KEY_NAME)
    else:
        paths.config_file().unlink()

    assert LOOKUPS.isdisjoint(permitted_capabilities(fake_openai, rpc))


def test_chat_offers_every_lookup_once_the_server_has_the_key_and_the_price_list(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    assert set(permitted_capabilities(fake_openai, rpc)) >= LOOKUPS
