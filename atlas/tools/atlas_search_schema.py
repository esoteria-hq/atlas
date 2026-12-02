"""What `FindProspectCompanies` and `FindProspects` offer the model and read from its call: the
company filters both take, the hiring filters of a company search and the people filters of a
people search, each named in the words Blitz's searches use (its industries, funding stages,
levels and departments) without ever naming Blitz."""

from typing import cast

from atlas.integrations.blitz_search import CompanyFilters, Hiring, PeopleFilters
from atlas.tools.registry import JsonObject

SIZES = ("1-10", "11-50", "51-200", "201-500", "501-1000", "1001-5000", "5001-10000", "10001+")
FUNDING_STAGES = (
    "Pre seed",
    "Seed",
    "Series A",
    "Series B",
    "Series C",
    "Series D",
    "Series E-J",
    "Series unknown",
    "Angel",
    "Grant",
    "Private equity",
    "Debt financing",
    "Convertible note",
    "Corporate round",
    "Equity crowdfunding",
    "Product crowdfunding",
    "Secondary market",
    "Initial coin offering",
    "Non equity assistance",
    "Post IPO equity",
    "Post IPO debt",
    "Post IPO secondary",
    "Undisclosed",
)
LEVELS = ("C-Team", "VP", "Director", "Manager", "Staff", "Other")
DEPARTMENTS = (
    "Sales & Business Development",
    "Advertising & Marketing",
    "General Business & Management",
    "Finance & Accounting",
    "Operations",
    "Engineering",
    "Information Technology",
    "Research & Development",
    "Human Resources",
    "Customer/Client Service",
    "Legal",
    "Purchasing",
    "Supply Chain & Logistics",
    "Manufacturing & Production",
    "Healthcare & Human Services",
    "Education",
    "Science",
    "Construction",
    "Public Administration & Safety",
    "Art, Culture and Creative Professionals",
    "Writing/Editing",
    "Other",
)

_WORDS: JsonObject = {"type": "array", "items": {"type": "string"}}
_WHOLE: JsonObject = {"type": "integer"}


def _enum(values: tuple[str, ...], description: str) -> JsonObject:
    return {
        "type": "array",
        "items": {"type": "string", "enum": list(values)},
        "description": description,
    }


_COMPANY_FILTERS: JsonObject = {
    "industries": {
        **_WORDS,
        "description": "LinkedIn's industry names exactly, such as “Financial Services” or"
        " “Software Development”; a narrower kind of business goes in keywords.",
    },
    "keywords": {**_WORDS, "description": "Words in what the company does, such as fintech."},
    "exclude_keywords": {**_WORDS, "description": "Leave out companies with these words."},
    "sizes": _enum(SIZES, "Employee ranges."),
    "employees_min": {**_WHOLE, "description": "The fewest employees."},
    "employees_max": {**_WHOLE, "description": "The most employees."},
    "hq_countries": {**_WORDS, "description": "Headquarters' country codes, such as US or GB."},
    "hq_states": {**_WORDS, "description": "Headquarters' states or regions."},
    "hq_cities": {**_WORDS, "description": "Headquarters' cities."},
    "funding_stages": _enum(FUNDING_STAGES, "The last funding round's type."),
    "funded_since": {"type": "integer", "description": "The last round's earliest year."},
    "total_funding_min": {"type": "integer", "description": "In US dollars."},
    "total_funding_max": {"type": "integer", "description": "In US dollars."},
    "revenue_min": {"type": "integer", "description": "Yearly, in US dollars."},
    "revenue_max": {"type": "integer", "description": "Yearly, in US dollars."},
}
_NAMING: JsonObject = {
    "name": {
        "type": "string",
        "description": "Required. A short name for the list, as the user would say it.",
    },
    "ask": {"type": "string", "description": "The user's ask, in their words."},
}

COMPANIES: JsonObject = {
    "description": (
        "Find companies with Atlas's own lookups, inside the Sales quote the user paid for in"
        " this task (refused without one): by industry, keywords, size, headquarters, funding"
        " and revenue, or by who is hiring for which jobs (with hiring, no funding or revenue)."
        " Keeps them as a company list; find the people at them with FindProspects. Each"
        " company found is charged against the quote; a search finding nothing is free. Not for"
        " the user's own Apollo (FindApolloProspects) or one company the user names (web"
        " research). Returns how many were found and the list's first rows."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            **_NAMING,
            **_COMPANY_FILTERS,
            "hiring_for": {
                **_WORDS,
                "description": "Job titles they're hiring for now; [Exact title] in brackets"
                " for that title only.",
            },
            "hiring_within_days": {
                "type": "integer",
                "description": "Only jobs posted in the last this many days.",
            },
            "most": {
                "type": "integer",
                "description": "How many companies at most; default what the quote has left.",
            },
        },
        "required": ["name"],
    },
}

PEOPLE: JsonObject = {
    "description": (
        "Find people with Atlas's own lookups, inside the Sales quote the user paid for in this"
        " task (refused without one): by title, level, department and where they are, at the"
        " companies on a company list (from FindProspectCompanies), at companies these filters"
        " match, or anywhere. With per_company, at most that many at each company on the list."
        " Keeps them as a prospect list (no emails yet: find them with FindProspectEmails). Each"
        " person found is charged against the quote; a search finding nothing is free. Not for"
        " the user's own Apollo (FindApolloProspects). Returns how many were found and the"
        " list's first rows."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            **_NAMING,
            "companies": {"type": "string", "description": "A company list's id or name."},
            "per_company": {
                "type": "integer",
                "description": "At most this many people (up to 50) at each company on the list.",
            },
            "titles": {
                **_WORDS,
                "description": "Job titles, matched as words; [Exact title] in brackets for"
                " that title only.",
            },
            "exclude_titles": {**_WORDS, "description": "Leave out people with these titles."},
            "levels": _enum(LEVELS, "Seniority."),
            "departments": _enum(DEPARTMENTS, "Their job's department."),
            "person_countries": {**_WORDS, "description": "Where they are: country codes."},
            "person_cities": {**_WORDS, "description": "Where they are: cities."},
            "recent_hires": {
                "type": "boolean",
                "description": "Only people who started their job in the last 90 days.",
            },
            **_COMPANY_FILTERS,
            "most": {
                "type": "integer",
                "description": "How many people at most; default what the quote has left.",
            },
        },
        "required": ["name"],
    },
}


def company_filters(args: JsonObject) -> CompanyFilters:
    return CompanyFilters(
        industries=words(args, "industries"),
        keywords=words(args, "keywords"),
        exclude_keywords=words(args, "exclude_keywords"),
        sizes=tuple(each for each in words(args, "sizes") if each in SIZES),
        employees_min=whole(args, "employees_min"),
        employees_max=whole(args, "employees_max"),
        hq_countries=tuple(each.upper() for each in words(args, "hq_countries")),
        hq_states=words(args, "hq_states"),
        hq_cities=words(args, "hq_cities"),
        funding_stages=tuple(
            each for each in words(args, "funding_stages") if each in FUNDING_STAGES
        ),
        funded_since=whole(args, "funded_since"),
        total_funding_min=whole(args, "total_funding_min"),
        total_funding_max=whole(args, "total_funding_max"),
        revenue_min=whole(args, "revenue_min"),
        revenue_max=whole(args, "revenue_max"),
    )


def hiring_of(args: JsonObject) -> Hiring:
    return Hiring(titles=words(args, "hiring_for"), within_days=whole(args, "hiring_within_days"))


def people_filters(args: JsonObject) -> PeopleFilters:
    return PeopleFilters(
        titles=words(args, "titles"),
        exclude_titles=words(args, "exclude_titles"),
        levels=tuple(each for each in words(args, "levels") if each in LEVELS),
        functions=tuple(each for each in words(args, "departments") if each in DEPARTMENTS),
        countries=tuple(each.upper() for each in words(args, "person_countries")),
        cities=words(args, "person_cities"),
        recent_hires=args.get("recent_hires") is True,
    )


def words(args: JsonObject, name: str) -> tuple[str, ...]:
    """A list of words, or one as text, kept whole: Blitz's own values hold commas."""
    value = args.get(name)
    given = cast(list[object], value) if isinstance(value, list) else [value]
    return tuple(each.strip() for each in given if isinstance(each, str) and each.strip())


def whole(args: JsonObject, name: str) -> int | None:
    """A positive whole number; None when missing or not one."""
    value = args.get(name)
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None
