"""A Rolodex page's top block: the YAML fields above its markdown that code reads (the Rolodex's
tabs, Left out, Worth, CRM links, a group's members, a deal page's company entry, a topic's
people), and the check every written page passes (.scratch/rolodex-wiki/spec.md, A page;
docs/adr/2026-11-26-deals-and-topics-get-rolodex-pages.md)."""

import datetime
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal, cast

import yaml

from atlas import phone_numbers
from atlas.store.rolodex_overview import problems as overview_problems

Kind = Literal["person", "company", "group", "deal", "topic"]
# The kinds of page the app shows; group pages are read by Atlas's page tools only, until the
# app's wire contract names them.
SHOWN_KINDS: frozenset[str] = frozenset({"person", "company", "deal", "topic"})
# Each kind's folder: the one list every reader of a page's path takes them from.
FOLDERS: dict[str, Kind] = {
    "people": "person",
    "companies": "company",
    "groups": "group",
    "deals": "deal",
    "topics": "topic",
}
# A page's path without .md, as a link writes it (`people/priya-shah`, `deals/northwind-pilot`).
PAGE_LINK = rf"(?:{'|'.join(FOLDERS)})/[a-z0-9][a-z0-9-]*"

RELATIONSHIPS = frozenset(
    {
        "client",
        "prospect",
        "partner",
        "investor",
        "advisor",
        "vendor",
        "personal",
        "not_needed",
        "unsure",
    }
)
STAGES = frozenset({"contacted", "replied", "meeting", "negotiating", "won", "lost"})
LEFT_OUT_BY = frozenset({"them", "user"})
OWED_BY = frozenset({"user", "them"})
CRM_OWNERS = frozenset({"user", "teammate"})

_PERSON_FIELDS = frozenset(
    {
        "kind",
        "name",
        "other_names",
        "handles",
        "company",
        "title",
        "relationship",
        "colleague",
        "pitch",
        "left_out",
        "last_touch",
        "waiting_on_user",
        "owes",
        "crm",
        "labels",
        "updated",
        "overview",
    }
)
_COMPANY_FIELDS = frozenset(
    {
        "kind",
        "name",
        "other_names",
        "domains",
        "website",
        "industry",
        "relationship",
        "crm",
        "deals",
        "labels",
        "updated",
        "overview",
    }
)
_GROUP_FIELDS = frozenset(
    {"kind", "name", "other_names", "company", "members", "labels", "updated", "overview"}
)
_DEAL_PAGE_FIELDS = frozenset(
    {"kind", "name", "other_names", "company", "deal", "people", "labels", "updated", "overview"}
)
_TOPIC_FIELDS = frozenset(
    {"kind", "name", "other_names", "people", "companies", "labels", "updated", "overview"}
)
_DEAL_FIELDS = frozenset(
    {
        "name",
        "stage",
        "crm_stage",
        "amount",
        "currency",
        "close",
        "next_step",
        "people",
        "crm",
        "source",
        "page",
    }
)
# What a deal's entry on its company page holds alone, so its deal page never disagrees with it.
_ENTRY_ONLY = frozenset({"stage", "crm_stage", "amount", "currency", "close", "next_step", "crm"})
_FENCE = re.compile(r"\A---\n(.*?\n)---\n?", re.DOTALL)
_PAGE_PATH = re.compile(PAGE_LINK + r"\.md")
_FIELDS: dict[Kind, frozenset[str]] = {
    "person": _PERSON_FIELDS,
    "company": _COMPANY_FIELDS,
    "group": _GROUP_FIELDS,
    "deal": _DEAL_PAGE_FIELDS,
    "topic": _TOPIC_FIELDS,
}
_PHONE = re.compile(r"\+?[(0-9][0-9 ().-]{5,}[0-9]")
# An address with its name, as a header writes it: `Priya Shah <priya@northwind.com>`.
_NAMED_ADDRESS = re.compile(r"[^<>]*<\s*([^<>\s]+@[^<>\s]+)\s*>")
_HANDLE_KINDS = ("slack:", "whatsapp:", "linkedin:")
_CURRENCY = re.compile(r"[A-Z]{3}")


@dataclass(frozen=True)
class TopBlock:
    """A page's top block once it passed the check; `fields` is the YAML as written."""

    kind: Kind
    name: str
    handles: tuple[str, ...]
    fields: Mapping[str, Any]

    @property
    def left_out(self) -> str | None:
        value = _as_map(self.fields.get("left_out"))
        return str(value["by"]) if value is not None else None

    @property
    def labels(self) -> tuple[str, ...]:
        return tuple(str(label) for label in _as_list(self.fields.get("labels")) or ())


class TopBlockProblem(ValueError):
    """A top block that fails the check, with every problem found, in words the model reads."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


class _NoSuchDate(str):
    """A date as a top block writes it that the calendar doesn't have (2026-11-31)."""

    __slots__ = ()


class _Loader(yaml.SafeLoader):
    """Safe YAML that reads a date the calendar doesn't have as `_NoSuchDate`, for the check to
    name by its field, where PyYAML raises a ValueError of its own; and reads a number only as
    it is plainly written (`40000`, `-1.5`, `40_000`), so words such as `007`, `+14155550100`,
    `1:30`, `0x1F` or `.inf` stay the words they are."""


_INT = "tag:yaml.org,2002:int"
_FLOAT = "tag:yaml.org,2002:float"
_PLAIN_NUMBERS = [
    (_INT, re.compile(r"^-?(?:0|[1-9][0-9_]*)$")),
    (
        _FLOAT,
        re.compile(r"^-?(?:0|[1-9][0-9_]*)(?:\.[0-9_]+(?:[eE][-+]?[0-9]+)?|[eE][-+]?[0-9]+)$"),
    ),
]
_Loader.yaml_implicit_resolvers = {
    first: [
        *((tag, pattern) for tag, pattern in resolvers if tag not in (_INT, _FLOAT)),
        *(_PLAIN_NUMBERS if first in "-0123456789" else ()),
    ]
    for first, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
}


def _timestamp(loader: yaml.SafeLoader, node: yaml.ScalarNode) -> object:
    try:
        return loader.construct_yaml_timestamp(node)
    except ValueError:
        return _NoSuchDate(node.value)


_Loader.add_constructor("tag:yaml.org,2002:timestamp", _timestamp)


def kind_of_path(path: str) -> Kind | None:
    """The kind of page a folder path holds: people/… a person, companies/… a company,
    groups/… a group (a team, a buying committee), deals/… a deal with a story, topics/… work
    several people share."""
    if not _PAGE_PATH.fullmatch(path):
        return None
    return FOLDERS[path.split("/", 1)[0]]


def is_page_path(path: str) -> bool:
    return _PAGE_PATH.fullmatch(path) is not None


def path_words(path: str) -> str:
    """A page not written yet named by its path, as a link to it is: companies/initech-labs reads
    Initech Labs."""
    slug = path.removesuffix(".md").rsplit("/", 1)[-1]
    return " ".join(word.capitalize() for word in slug.split("-") if word)


def company_name(company: str, named: str | None) -> str:
    """A person's company as the app shows it beside their name: the name on its page (`named`,
    the index's), else its path's words. `company` is the top block's link, companies/globex."""
    return named or path_words(company)


def split_page(text: str) -> tuple[str | None, str]:
    """The top block's YAML (None when the page has none) and the markdown below it."""
    match = _FENCE.match(text)
    if match is None:
        return None, text
    return match.group(1), text[match.end() :]


def top_fields(raw: str) -> object:
    """A top block's YAML as the check reads it: every reader that writes the block back reads
    it so, so a field it doesn't change keeps what it says. Raises yaml.YAMLError."""
    return yaml.load(raw, Loader=_Loader)


def parse_top_block(text: str, path: str) -> TopBlock:
    """The page at `path`'s top block, checked; raises TopBlockProblem naming every problem."""
    kind = kind_of_path(path)
    if kind is None:
        folders = ", ".join(f"{folder}/<slug>.md" for folder in FOLDERS)
        raise TopBlockProblem([f"{path} is not one of {folders}"])
    raw, _ = split_page(text)
    if raw is None:
        raise TopBlockProblem(["a page starts with its top block between two --- lines"])
    try:
        loaded = top_fields(raw)
    except yaml.YAMLError as error:
        raise TopBlockProblem([f"the top block is not YAML: {error}"]) from error
    fields = _as_map(loaded)
    if fields is None:
        raise TopBlockProblem(["the top block is not a set of fields"])
    problems = _no_such_dates(fields) or _check(fields, kind)
    if problems:
        raise TopBlockProblem(problems)
    given = _as_list(fields.get("handles")) or []
    handles = tuple(dict.fromkeys(normal_handle(str(h)) for h in given))
    return TopBlock(kind, str(fields["name"]).strip(), handles, fields)


def normal_handle(handle: str) -> str:
    """One handle as the Rolodex compares them, however it is written: an email lowercased (from
    `Name <address>` and `mailto:` too), a phone in international form (from `tel:` too; one
    written without its country read in the user's region, else as + and its digits), a Slack,
    WhatsApp or LinkedIn handle with its kind; anything else as given, trimmed."""
    given = handle.strip()
    lowered = given.lower()
    if lowered.startswith("whatsapp:"):
        return "whatsapp:" + _phone(given.split(":", 1)[1])
    if lowered.startswith(_HANDLE_KINDS):
        kind, rest = given.split(":", 1)
        return f"{kind.lower()}:{rest.strip()}"
    if lowered.startswith(("mailto:", "tel:")):
        given = given.split(":", 1)[1].strip()
    if "@" in given:
        named = _NAMED_ADDRESS.fullmatch(given)
        return (named.group(1) if named else given).lower()
    if _PHONE.fullmatch(given):
        return _phone(given)
    return given


def is_handle(text: str) -> bool:
    """Whether `text` is one handle alone (an email address, a phone, a Slack, WhatsApp or
    LinkedIn handle), not words that hold one."""
    given = text.strip()
    if given.lower().startswith(_HANDLE_KINDS) or _PHONE.fullmatch(given):
        return True
    return "@" in given and len(given.split()) == 1


def _phone(written: str) -> str:
    """A phone in international form (audit 2026-11-16, issue 12: Left out as "+1 (415)
    555-0100" missed "(415) 555-0100"); + and its digits when it can't be read as one."""
    region = None if written.strip().startswith("+") else phone_numbers.user_region()
    return phone_numbers.international(written, region) or "+" + re.sub(r"[^0-9]", "", written)


def _no_such_dates(value: object, where: str = "") -> list[str]:
    """Each date under `value` that the calendar doesn't have, named by the field holding it."""
    if isinstance(value, _NoSuchDate):
        return [f"{where} is {value}, a date the calendar doesn't have"]
    if isinstance(value, dict):
        inside = [
            (f"{where}.{key}" if where else str(key), item)
            for key, item in cast("dict[object, object]", value).items()
        ]
    elif isinstance(value, list):
        inside = [(f"{where}[{i}]", item) for i, item in enumerate(cast("list[object]", value))]
    else:
        return []
    return [problem for field, item in inside for problem in _no_such_dates(item, field)]


def _check(fields: dict[str, Any], kind: Kind) -> list[str]:
    allowed = _FIELDS[kind]
    problems = [_unknown(key, kind, allowed) for key in fields if key not in allowed]
    if fields.get("kind") != kind:
        problems.append(f"kind must be {kind} for a page in {_folder(kind)}/")
    name = fields.get("name")
    if isinstance(name, bool | int | float):
        problems.append(
            "name is text: write it in quotes (name: '…'), or YAML reads it as a number or yes/no"
        )
    elif not isinstance(name, str) or not name.strip():
        problems.append("name is required")
    if not _is_date(fields.get("updated")):
        problems.append("updated is required, as a date (2026-10-23)")
    problems += _check_texts(fields, "other_names", "labels")
    relationship = fields.get("relationship")
    if relationship is not None and relationship not in RELATIONSHIPS:
        problems.append(f"relationship must be one of {', '.join(sorted(RELATIONSHIPS))}")
    if "crm" in fields:
        problems += _check_crm(fields["crm"], "crm")
    if "overview" in fields:
        problems += overview_problems(fields["overview"])
    if kind == "person":
        problems += _check_person(fields)
    elif kind == "company":
        problems += _check_company(fields)
    elif kind == "group":
        problems += _check_group(fields)
    elif kind == "deal":
        problems += _check_deal_page(fields)
    else:
        problems += _check_paths(fields, "people", "person")
        problems += _check_paths(fields, "companies", "company")
    return problems


def _unknown(key: str, kind: Kind, allowed: frozenset[str]) -> str:
    if kind == "deal" and key in _ENTRY_ONLY:
        return (
            f"{key} stays in its company page's deals entry, its one home: say it below in words"
            " from there, never as a field here"
        )
    return f"unknown field {key!r} (a {kind} page takes {', '.join(sorted(allowed))})"


def _check_deal_page(fields: dict[str, Any]) -> list[str]:
    problems = (
        _check_company_link(fields)
        if fields.get("company") is not None
        else ["company is required: the company page whose deals entry this is (companies/…)"]
    )
    deal = fields.get("deal")
    if not isinstance(deal, str) or not deal.strip():
        problems.append("deal is required: the name of its entry in the company page's deals")
    return problems + _check_paths(fields, "people", "person")


def _check_paths(fields: dict[str, Any], key: str, kind: Kind) -> list[str]:
    value = fields.get(key)
    if value is None:
        return []
    items = _as_list(value)
    if items is None or not _paths_of(items, kind):
        example = f"{_folder(kind)}/{'priya-shah' if kind == 'person' else 'northwind'}"
        return [f"{key} are {kind} pages' paths without .md ({example})"]
    return []


def _check_person(fields: dict[str, Any]) -> list[str]:
    problems = _check_texts(fields, "handles") + _check_company_link(fields)
    for flag in ("colleague", "pitch", "waiting_on_user"):
        if flag in fields and not isinstance(fields[flag], bool):
            problems.append(f"{flag} is true or false")
    if fields.get("last_touch") is not None and not _is_date(fields["last_touch"]):
        problems.append("last_touch is a date")
    left_out = _as_map(fields.get("left_out"))
    if fields.get("left_out") is not None and not (
        left_out is not None
        and left_out.get("by") in LEFT_OUT_BY
        and isinstance(left_out.get("source"), str)
        and (left_out.get("why") is None or isinstance(left_out["why"], str))
        and set(left_out) <= {"by", "source", "why"}
    ):
        problems.append(
            "left_out is null or {by: them|user, source: <source note or chat>, why: <words>}"
        )
    for i, item in enumerate(_items(fields, "owes", problems)):
        owed = _as_map(item)
        if not (
            owed is not None
            and owed.get("who") in OWED_BY
            and isinstance(owed.get("what"), str)
            and isinstance(owed.get("source"), str)
            and (owed.get("due") is None or _is_date(owed["due"]))
            and set(owed) <= {"who", "what", "due", "source"}
        ):
            problems.append(f"owes[{i}] is {{who: user|them, what, due: <date>?, source}}")
    return problems


def _check_group(fields: dict[str, Any]) -> list[str]:
    members = _as_list(fields.get("members"))
    if not members or not _person_paths(members):
        return [
            "members are person pages' paths without .md (people/priya-shah), at least one",
            *_check_company_link(fields),
        ]
    return _check_company_link(fields)


def _check_company_link(fields: dict[str, Any]) -> list[str]:
    company = fields.get("company")
    if company is not None and not (
        isinstance(company, str) and kind_of_path(company + ".md") == "company"
    ):
        return ["company is a company page's path without .md (companies/northwind)"]
    return []


def _person_paths(items: list[Any]) -> bool:
    return _paths_of(items, "person")


def _paths_of(items: list[Any], kind: Kind) -> bool:
    return all(isinstance(p, str) and kind_of_path(p + ".md") == kind for p in items)


def _check_company(fields: dict[str, Any]) -> list[str]:
    problems = _check_texts(fields, "domains")
    for key in ("website", "industry"):
        if fields.get(key) is not None and not isinstance(fields[key], str):
            problems.append(f"{key} is text")
    for i, deal in enumerate(_items(fields, "deals", problems)):
        problems += _check_deal(deal, f"deals[{i}]")
    return problems


def _check_deal(item: object, where: str) -> list[str]:
    deal = _as_map(item)
    if deal is None:
        return [f"{where} is a deal's fields"]
    problems = [f"{where}: unknown field {key!r}" for key in deal if key not in _DEAL_FIELDS]
    if not isinstance(deal.get("name"), str):
        problems.append(f"{where}.name is required")
    if deal.get("stage") not in STAGES:
        problems.append(f"{where}.stage must be one of {', '.join(sorted(STAGES))}")
    amount = deal.get("amount")
    if amount is not None:
        if isinstance(amount, bool) or not isinstance(amount, int | float):
            problems.append(f"{where}.amount is a number")
        if not (isinstance(deal.get("currency"), str) and _CURRENCY.fullmatch(deal["currency"])):
            problems.append(f"{where} has an amount, so it needs its currency (USD, EUR, …)")
    if deal.get("close") is not None and not _is_date(deal["close"]):
        problems.append(f"{where}.close is a date")
    if deal.get("next_step") is not None and not isinstance(deal["next_step"], str):
        problems.append(f"{where}.next_step is text")
    people = _as_list(deal.get("people") or [])
    if people is None or not _person_paths(people):
        problems.append(f"{where}.people are person pages' paths without .md (people/priya-shah)")
    if "crm" in deal:
        problems += _check_crm(deal["crm"], f"{where}.crm")
    page = deal.get("page")
    if page is not None and not (isinstance(page, str) and kind_of_path(page + ".md") == "deal"):
        problems.append(f"{where}.page is a deal page's path without .md (deals/northwind-pilot)")
    return problems


def _check_crm(value: object, where: str) -> list[str]:
    if value is None:
        return []
    crm = _as_map(value)
    if not (
        crm is not None
        and isinstance(crm.get("account"), str)
        and isinstance(crm.get("record"), str)
        and crm.get("owner") in CRM_OWNERS
        and set(crm) <= {"account", "record", "owner"}
    ):
        return [
            f"{where} is {{account, record, owner: user|teammate}}, account and record as text"
            " (in quotes when YAML would read them as a number: record: '9981')"
        ]
    return []


def _check_texts(fields: dict[str, Any], *keys: str) -> list[str]:
    return [
        f"{key} is a list of text (an item YAML would read as a number or yes/no in quotes:"
        " ['1917'])"
        for key in keys
        if fields.get(key) is not None and not _texts(fields[key])
    ]


def _texts(value: object) -> bool:
    items = _as_list(value)
    return items is not None and all(isinstance(v, str) for v in items)


def _items(fields: dict[str, Any], key: str, problems: list[str]) -> list[Any]:
    value = fields.get(key)
    if value is None:
        return []
    items = _as_list(value)
    if items is None:
        problems.append(f"{key} is a list")
        return []
    return items


def _as_map(value: object) -> dict[str, Any] | None:
    return cast("dict[str, Any]", value) if isinstance(value, dict) else None


def _as_list(value: object) -> list[Any] | None:
    return cast("list[Any]", value) if isinstance(value, list) else None


def _is_date(value: object) -> bool:
    if isinstance(value, datetime.date):
        return True
    if isinstance(value, str):
        try:
            datetime.date.fromisoformat(value)
        except ValueError:
            return False
        return True
    return False


def _folder(kind: Kind) -> str:
    return next(folder for folder, its in FOLDERS.items() if its == kind)
