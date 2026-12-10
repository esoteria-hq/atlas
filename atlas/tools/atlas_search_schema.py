"""What `FindProspectCompanies` and `FindProspects` offer the model and read from its call."""

from typing import Literal, cast, get_args

from pydantic import BaseModel, Field

from atlas.integrations.blitz_search import CompanyFilters, Hiring, PeopleFilters
from atlas.tools.registry import JsonObject, schema_from_model

SizeLiteral = Literal[
    "1-10", "11-50", "51-200", "201-500", "501-1000", "1001-5000", "5001-10000", "10001+"
]
FundingStageLiteral = Literal[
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
]
LevelLiteral = Literal["C-Team", "VP", "Director", "Manager", "Staff", "Other"]
DepartmentLiteral = Literal[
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
]

SIZES: tuple[str, ...] = get_args(SizeLiteral)
FUNDING_STAGES: tuple[str, ...] = get_args(FundingStageLiteral)
LEVELS: tuple[str, ...] = get_args(LevelLiteral)
DEPARTMENTS: tuple[str, ...] = get_args(DepartmentLiteral)


class _CompanyFilterParams(BaseModel):
    name: str = Field(
        description="Required. A short name for the list, as the user would say it.",
    )
    ask: str | None = Field(default=None, description="The user's ask, in their words.")
    industries: list[str] | None = Field(
        default=None,
        description="LinkedIn's industry names exactly, such as “Financial Services” or"
        " “Software Development”; a narrower kind of business goes in keywords.",
    )
    keywords: list[str] | None = Field(
        default=None, description="Words in what the company does, such as fintech."
    )
    exclude_keywords: list[str] | None = Field(
        default=None, description="Leave out companies with these words."
    )
    sizes: list[SizeLiteral] | None = Field(default=None, description="Employee ranges.")
    employees_min: int | None = Field(default=None, description="The fewest employees.")
    employees_max: int | None = Field(default=None, description="The most employees.")
    hq_countries: list[str] | None = Field(
        default=None, description="Headquarters' country codes, such as US or GB."
    )
    hq_states: list[str] | None = Field(
        default=None, description="Headquarters' states or regions."
    )
    hq_cities: list[str] | None = Field(default=None, description="Headquarters' cities.")
    funding_stages: list[FundingStageLiteral] | None = Field(
        default=None, description="The last funding round's type."
    )
    funded_since: int | None = Field(default=None, description="The last round's earliest year.")
    total_funding_min: int | None = Field(default=None, description="In US dollars.")
    total_funding_max: int | None = Field(default=None, description="In US dollars.")
    revenue_min: int | None = Field(default=None, description="Yearly, in US dollars.")
    revenue_max: int | None = Field(default=None, description="Yearly, in US dollars.")


class FindProspectCompaniesParams(_CompanyFilterParams):
    hiring_for: list[str] | None = Field(
        default=None,
        description="Job titles they're hiring for now; [Exact title] in brackets"
        " for that title only.",
    )
    hiring_within_days: int | None = Field(
        default=None, description="Only jobs posted in the last this many days."
    )
    most: int | None = Field(
        default=None, description="How many companies at most; default what the quote has left."
    )


class FindProspectsParams(_CompanyFilterParams):
    companies: str | None = Field(default=None, description="A company list's id or name.")
    per_company: int | None = Field(
        default=None,
        description="At most this many people (up to 50) at each company on the list.",
    )
    titles: list[str] | None = Field(
        default=None,
        description="Job titles, matched as words; [Exact title] in brackets for that title only.",
    )
    exclude_titles: list[str] | None = Field(
        default=None, description="Leave out people with these titles."
    )
    levels: list[LevelLiteral] | None = Field(default=None, description="Seniority.")
    departments: list[DepartmentLiteral] | None = Field(
        default=None, description="Their job's department."
    )
    person_countries: list[str] | None = Field(
        default=None, description="Where they are: country codes."
    )
    person_cities: list[str] | None = Field(default=None, description="Where they are: cities.")
    recent_hires: bool | None = Field(
        default=None, description="Only people who started their job in the last 90 days."
    )
    most: int | None = Field(
        default=None, description="How many people at most; default what the quote has left."
    )


COMPANIES: JsonObject = schema_from_model(
    "Find companies with Atlas's own lookups, inside the Sales quote the user paid for in"
    " this task (refused without one): by industry, keywords, size, headquarters, funding"
    " and revenue, or by who is hiring for which jobs (with hiring, no funding or revenue)."
    " Keeps them as a company list; find the people at them with FindProspects. Each"
    " company found is charged against the quote; a search finding nothing is free. Not for"
    " the user's own Apollo (FindApolloProspects) or one company the user names (web"
    " research). Returns how many were found and the list's first rows.",
    FindProspectCompaniesParams,
)

PEOPLE: JsonObject = schema_from_model(
    "Find people with Atlas's own lookups, inside the Sales quote the user paid for in this"
    " task (refused without one): by title, level, department and where they are, at the"
    " companies on a company list (from FindProspectCompanies), at companies these filters"
    " match, or anywhere. With per_company, at most that many at each company on the list."
    " Keeps them as a prospect list (no emails yet: find them with FindProspectEmails). Each"
    " person found is charged against the quote; a search finding nothing is free. Not for"
    " the user's own Apollo (FindApolloProspects). Returns how many were found and the"
    " list's first rows.",
    FindProspectsParams,
)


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
