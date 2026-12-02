"""Match observed provider argument identities against current and legacy campaign exclusions."""

import sqlite3
from email.utils import parseaddr
from typing import Any, cast

from atlas.apps import CreditAction, app_named
from atlas.integrations.app_actions import value_at
from atlas.store.left_out import left_out_people
from atlas.store.prospects import Prospect, is_left_out
from atlas.store.rolodex_rules import is_address


def addresses_problem(database: sqlite3.Connection, addresses: list[str]) -> str | None:
    """Normalize display addresses; unresolved name-only exclusions need addresses first."""
    from atlas.store.campaign_bounces import bounced

    excluded = left_out_people(database)
    addresses = [parseaddr(address)[1] for address in addresses]
    blocked = [
        address
        for address in addresses
        if is_left_out(Prospect(name="", email=address), excluded) or bounced(database, address)
    ]
    if blocked:
        return "Current exclusions prevent sending to: " + ", ".join(blocked)
    if any(not person.email for person in excluded):
        return "Resolve name-only exclusions to email identities before sending."
    return None


def lookup_problem(
    database: sqlite3.Connection, arguments: dict[str, Any], *, app_id: str, action: str
) -> str | None:
    """Targeted spending needs checkable identities; declared broad searches filter results.

    Field aliases match supported API/MCP layouts. Icypeas's positional batch schema is explicit;
    unknown positional or opaque personal inputs do not establish eligibility.
    """
    excluded = left_out_people(database)
    if not excluded:
        return None
    app = app_named(app_id)
    declared = next((c for c in app.credits if c.action == action), None) if app else None
    if declared is None:
        return _unresolved()
    targeted = declared.person_lookup
    if (
        app_id == "icypeas"
        and action in {"findUrls", "scrapeMany"}
        and arguments.get("type") == "company"
    ):
        targeted = False
    items = list(_objects(arguments))
    targets: list[object] = []
    if app_id == "icypeas" and action == "startBulkSearch":
        rows = arguments.get("data")
        if not isinstance(rows, list):
            return _unresolved()
        for row in cast(list[Any], rows):
            if not isinstance(row, list):
                return _unresolved()
            values = cast(list[Any], row)
            if arguments.get("task") == "email-search" and len(values) == 3:
                row_fields: dict[str, Any] = dict(
                    zip(("firstname", "lastname", "domainOrCompany"), values, strict=True)
                )
                items.append(row_fields)
                targets.append(row_fields)
            elif arguments.get("task") == "email-verification" and len(values) == 1:
                items.append({"email": values[0]})
                targets.append(values[0])
            elif arguments.get("task") == "domain-search" and len(values) == 1:
                targeted = False
            else:
                return _unresolved()
    elif targeted:
        if _positional(arguments):
            return _unresolved()
        targets = _targets(arguments, declared)
    identities = [_person(item) for item in items]
    for person in identities:
        if is_left_out(person, excluded):
            return "Current exclusions prevent paid work on: " + (person.email or person.name)
    for value in _strings(arguments):
        if is_address(email := parseaddr(value)[1]):
            identities.append(Prospect(name="", email=email))
            if is_left_out(identities[-1], excluded):
                return "Current exclusions prevent paid work on: " + email
    named_required = any(not person.email for person in excluded)
    if targeted and (
        not any(
            _has_identity(person) and (not named_required or bool(person.name and person.company))
            for person in identities
        )
        or any(not _known_target(target, named_required=named_required) for target in targets)
    ):
        return _unresolved()
    for item in items:
        keys = {_key(key): value for key, value in item.items()}
        if targeted and any(
            keys.get(key)
            for key in (
                "id",
                "personid",
                "employeeid",
                "contactid",
                "leadid",
                "linkedinurl",
                "profileurl",
            )
        ):
            return _unresolved()
    return None


def _person(item: dict[str, Any]) -> Prospect:
    fields = {_key(key): value for key, value in item.items()}
    company = _words(fields, "company", "companyname")
    ambiguous = _words(fields, "companyordomain", "domainorcompany")
    if not company and ambiguous and not any(mark in ambiguous for mark in (".", "/", "@")):
        company = ambiguous
    domain = _words(
        fields, "domain", "companydomain", "website", "domainorcompany", "companyordomain"
    )
    name = (
        _words(fields, "fullname")
        or " ".join(_words(fields, key) for key in ("firstname", "lastname")).strip()
    )
    if not name and (company or domain):
        name = _words(fields, "name")
    email = parseaddr(_words(fields, "email", "emailaddress"))[1]
    return Prospect(name=name, email=email, company=company, website=domain)


def _words(fields: dict[str, Any], *keys: str) -> str:
    return next(
        (
            value.strip()
            for key in keys
            if isinstance(value := fields.get(key), str) and value.strip()
        ),
        "",
    )


def _key(value: str) -> str:
    return value.casefold().replace("_", "").replace("-", "")


def _unresolved() -> str:
    return "Resolve targeted paid identities before checking current exclusions."


def _objects(value: object, depth: int = 0) -> list[dict[str, Any]]:
    if depth > 8:
        return []
    if isinstance(value, dict):
        item = cast(dict[str, Any], value)
        return [item, *(obj for child in item.values() for obj in _objects(child, depth + 1))]
    if isinstance(value, list):
        return [obj for child in cast(list[Any], value) for obj in _objects(child, depth + 1)]
    return []


def _strings(value: object, depth: int = 0) -> list[str]:
    if depth > 8:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [
            s for child in cast(dict[str, Any], value).values() for s in _strings(child, depth + 1)
        ]
    if isinstance(value, list):
        return [s for child in cast(list[Any], value) for s in _strings(child, depth + 1)]
    return []


def _positional(arguments: dict[str, Any]) -> bool:
    return any(
        isinstance(child, list) and any(isinstance(row, list) for row in cast(list[Any], child))
        for item in _objects(arguments)
        for child in item.values()
    )


def _has_identity(person: Prospect) -> bool:
    return is_address(person.email) or bool(person.name and (person.company or person.website))


def _known_target(value: object, *, named_required: bool) -> bool:
    if isinstance(value, str):
        return not named_required and is_address(parseaddr(value)[1])
    if not isinstance(value, dict):
        return False
    person = _person(cast(dict[str, Any], value))
    return _has_identity(person) and (not named_required or bool(person.name and person.company))


def _targets(arguments: dict[str, Any], declared: CreditAction | None) -> list[object]:
    value = value_at(arguments, declared.items) if declared and declared.items else None
    if isinstance(value, list):
        return cast(list[object], value)
    return [
        target
        for item in _objects(arguments)
        for found in item.values()
        if isinstance(found, list)
        and any(
            isinstance(value, dict)
            or isinstance(value, str)
            and (is_address(parseaddr(value)[1]) or value.startswith(("https://", "http://")))
            for value in cast(list[object], found)
        )
        for target in cast(list[object], found)
    ]


def campaign_problem(
    arguments: dict[str, Any],
    *,
    app_id: str,
    action: str,
    allowed: list[Prospect],
    limit: int,
) -> str | None:
    """Use existing credit metadata and identity aliases, never a second vendor catalogue."""
    app = app_named(app_id)
    declared = (
        next((credit for credit in app.credits if credit.action == action), None) if app else None
    )
    if declared is None:
        return (
            "This paid campaign operation has no bounded target metadata; "
            "inspect a supported route."
        )
    if not declared.person_lookup:
        size = value_at(arguments, declared.items) if declared.items else None
        if type(size) is int and 0 < size <= limit:
            return None
        return (
            "Bound paid discovery to the campaign count using the provider's supported count field."
        )
    targets = _targets(arguments, declared) or [arguments]
    if len(targets) > limit:
        return "This paid batch exceeds the campaign's requested count."
    for target in targets:
        person = (
            Prospect(name="", email=parseaddr(target)[1])
            if isinstance(target, str)
            else _person(cast(dict[str, Any], target))
            if isinstance(target, dict)
            else None
        )
        if person is None or not _has_identity(person):
            return (
                "Resolve each paid target to a current campaign person; opaque IDs "
                "need sourced identity."
            )
        if not any(_matches(person, candidate) for candidate in allowed):
            return "Paid work names an excluded or out-of-scope campaign person."
    return None


def _matches(person: Prospect, candidate: Prospect) -> bool:
    if person.email:
        return person.email.casefold() == candidate.email.casefold()
    return (
        person.name.casefold() == candidate.name.casefold()
        and bool(person.company or person.website)
        and (not person.company or person.company.casefold() == candidate.company.casefold())
        and (not person.website or person.website.casefold() == candidate.website.casefold())
    )
