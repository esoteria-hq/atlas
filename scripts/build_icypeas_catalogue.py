"""Builds atlas/integrations/catalogues/icypeas.json from Icypeas's API documentation
(`https://api-doc.icypeas.com`, read 2026-10-12), which publishes no OpenAPI description: each
method below is written from its page, under the API's base (`https://app.icypeas.com/api`).

A search for an email, a domain or a check is a job: Icypeas answers with the search's `_id` at
once, and its result is read with `readSearches` once its status is done. Left out: each search's
`custom` object (`webhookUrl` would have Icypeas send its result to another address).

Run by hand when Icypeas's API changes (`uv run python scripts/build_icypeas_catalogue.py`), and
commit the result: Atlas never fetches anything at runtime.
"""

from catalogue_steps import CATALOGUES, Json, check_unique_ids, parameter, write_catalogue

SOURCE = "https://api-doc.icypeas.com"
OUT = CATALOGUES / "icypeas.json"

# What a people or company search's query may hold, as its pages list the filters.
_PEOPLE_FILTERS = (
    "object: the filters, each {include: [...], exclude: [...]} or a range {'>=': n}: firstname,"
    " lastname, currentJobTitle, pastJobTitle, school, languages, skills, location,"
    " profileLocation, workLocation, totalYearsOfExperience, timeInCurrentCompany, keyword,"
    " currentCompanyName, currentCompanyWebsite, currentCompany.industry, currentCompany.headcount"
    " and their pastCompany ones"
)
_COMPANY_FILTERS = (
    "object: the filters, each {include: [...], exclude: [...]} or a range {'>=': n}: name,"
    " domain, lid, urn, companyId, type, industry, location, headcount, headcountGrowth,"
    " revenue, keyword"
)
_PAGE = (
    "object: {size, token}: size, the results it returns, 1 to 200; token, the pagination token"
    " the last page answered, for the next page of the same query"
)


def _method(
    method_id: str,
    path: str,
    about: str,
    *,
    body: Json | None = None,
    query: Json | None = None,
    reads: bool = True,
    hints: str = "",
    http_method: str = "POST",
) -> Json:
    entry: Json = {
        "id": method_id,
        "method": http_method,
        "path": path,
        "family": "",
        "about": about,
        "parameters": {
            name: parameter("query", "string", words, required=True)
            for name, words in (query or {}).items()
        },
        "reads": reads,
    }
    if body:
        entry["body"] = body
    if hints:
        entry["hints"] = hints
    return entry


METHODS: tuple[Json, ...] = (
    _method(
        "emailSearch",
        "/email-search",
        "Find someone's work email from their name and company: starts a search and answers its"
        " _id; read the result with readSearches. 1 credit for each email found.",
        body={
            "firstname": "string: the person's first name (can be empty if lastname is given)",
            "lastname": "string: the person's last name (can be empty if firstname is given)",
            "domainOrCompany": "string: their company's domain or name",
        },
        reads=False,
        hints="find someone's work email address from their name and company",
    ),
    _method(
        "domainSearch",
        "/domain-search",
        "Find the emails at a company's domain: starts a search and answers its _id; read the"
        " result with readSearches. 1 credit if emails are found.",
        body={"domainOrCompany": "string: the domain or the company's name"},
        reads=False,
        hints="emails at a company everyone who works there",
    ),
    _method(
        "emailVerification",
        "/email-verification",
        "Check whether an email address is deliverable: starts a check and answers its _id; read"
        " the result with readSearches. 0.1 credit per address checked.",
        body={"email": "string: the address to check"},
        reads=False,
        hints="check verify validate an email address deliverable bounce",
    ),
    _method(
        "startBulkSearch",
        "/bulk-search",
        "Start a bulk search of many rows at once: email searches, domain searches or checks, each"
        " row costing what its single search costs.",
        body={
            "name": "string: a name for the bulk search",
            "task": "string: email-search, domain-search or email-verification",
            "data": "array: the rows, each a list: [firstname, lastname, domainOrCompany] for an"
            " email search, [domainOrCompany] or [email] otherwise",
        },
        reads=False,
    ),
    _method(
        "readSearches",
        "/bulk-single-searchs/read",
        "Read the results of your searches: one by its _id, a bulk search's by its file, or your"
        " latest. A result whose status is NONE, SCHEDULED or IN_PROGRESS isn't done yet.",
        body={
            "mode": "string: single or bulk",
            "id": "string: the _id of the search to read",
            "file": "string: a bulk search's file id, for its rows",
            "limit": "integer: how many to read, at most 100 (10 when left out)",
            "next": "boolean: true for the next page, false for the one before",
            "sorts": "array: the sorts the last page answered, to page on from it",
        },
        hints="result of my search status found email",
    ),
    _method(
        "readBulkSearches",
        "/search-files/read",
        "List your bulk searches and how far each has got.",
        body={
            "limit": "integer: how many to list, at most 50 (10 when left out)",
            "file": "string: one bulk search's file id",
            "status": "string: in_progress or done",
            "next": "boolean: true for the next page, false for the one before",
            "sorts": "array: the sorts the last page answered, to page on from it",
        },
    ),
    _method(
        "findPeople",
        "/find-people",
        "Search Icypeas's people database by filters: answers a page of people with their job,"
        " company and profile. 0.02 credit for each person it returns.",
        body={"query": _PEOPLE_FILTERS, "pagination": _PAGE},
        hints="prospects leads people who work at a company by job title",
    ),
    _method(
        "countPeople",
        "/find-people/count",
        "Count the people in Icypeas's database a people search's filters match. Free.",
        body={"query": _PEOPLE_FILTERS},
        hints="how many prospects people match",
    ),
    _method(
        "findCompanies",
        "/find-companies",
        "Search Icypeas's company database by filters: answers a page of companies. 0.02 credit"
        " for each company it returns.",
        body={"query": _COMPANY_FILTERS, "pagination": _PAGE},
        hints="companies firms accounts by industry size location",
    ),
    _method(
        "countCompanies",
        "/find-companies/count",
        "Count the companies in Icypeas's database a company search's filters match. Free.",
        body={"query": _COMPANY_FILTERS},
        hints="how many companies match",
    ),
    _method(
        "reverseEmailLookup",
        "/reverse-email-lookup",
        "Find the professional profile behind a work email address. 10 credits if found.",
        body={"email": "string: a professional email address"},
        hints="who is behind this email profile",
    ),
    _method(
        "reverseEmailLookups",
        "/reverse-email-lookups",
        "Find the professional profiles behind 2 to 50 work email addresses. 10 credits for each"
        " found.",
        body={"data": "array: 2 to 50 professional email addresses"},
        hints="who is behind these emails profiles",
    ),
    _method(
        "scrapeProfile",
        "/scrape/profile",
        "Read a person's professional profile from its URL. 1.5 credits if found.",
        query={"url": "the profile's URL (https://www.linkedin.com/in/…)"},
        http_method="GET",
        hints="person profile details from linkedin url",
    ),
    _method(
        "scrapeCompany",
        "/scrape/company",
        "Read a company's profile from its URL. 0.5 credit if found.",
        query={"url": "the company page's URL (https://www.linkedin.com/company/…)"},
        http_method="GET",
        hints="company profile details from linkedin url",
    ),
    _method(
        "scrapeMany",
        "/scrape",
        "Read up to 50 people's or companies' profiles from their URLs. 1.5 credits for each"
        " person's found, 0.5 for each company's.",
        body={
            "type": "string: profile or company",
            "data": "array: up to 50 profile or company page URLs",
        },
    ),
    _method(
        "findProfileUrl",
        "/url-search/profile",
        "Find a person's profile URL from their name and company or job title. 1 credit if found.",
        body={
            "firstname": "string: the person's first name",
            "lastname": "string: the person's last name",
            "companyOrDomain": "string: their company's name or domain (can be empty if jobTitle"
            " is given)",
            "jobTitle": "string: their job title (can be empty if companyOrDomain is given)",
        },
        hints="linkedin url of a person",
    ),
    _method(
        "findCompanyUrl",
        "/url-search/company",
        "Find a company's profile URL from its name or domain. 1 credit if found.",
        body={"companyOrDomain": "string: the company's name or domain"},
        hints="linkedin url of a company",
    ),
    _method(
        "findUrls",
        "/url-search",
        "Find up to 50 people's or companies' profile URLs at once. 1 credit for each found.",
        body={
            "type": "string: profile or company",
            "data": "array: up to 50, each {firstname, lastname, companyOrDomain, jobTitle} for"
            " people or {companyOrDomain} for companies",
        },
    ),
    _method(
        "subscriptionInformation",
        "/a/actions/subscription-information",
        "Your Icypeas plan and the credits you have left, for your Icypeas login email.",
        body={"email": "string: the email you sign in to Icypeas with"},
        hints="my credits balance left plan",
    ),
)


def main() -> None:
    check_unique_ids(METHODS)
    operations = sorted(METHODS, key=lambda entry: entry["id"])
    write_catalogue(OUT, {"source": SOURCE, "operations": operations})
    print(f"wrote {len(operations)} Icypeas methods to {OUT}")


if __name__ == "__main__":
    main()
