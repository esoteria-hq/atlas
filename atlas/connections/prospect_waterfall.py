"""Multi-provider email enrichment waterfall across connected people-finder providers."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, replace
from typing import Any, cast
from urllib.parse import urlsplit

import httpx

from atlas.apps import app_named
from atlas.connections import apollo_emails, app_credits
from atlas.connections.apollo_people import prospect_of
from atlas.connections.reach import Reach, Using, reachable
from atlas.integrations.errors import ProviderError
from atlas.integrations.json_shapes import json_list, json_object
from atlas.store.prospects import Prospect, ProspectRow

logger = logging.getLogger(__name__)

DEFAULT_ORDER: tuple[str, ...] = ("hunter", "prospeo", "tomba", "icypeas", "blitz", "apollo")
CREDITS_PER_EMAIL = 1.0


@dataclass(frozen=True)
class WaterfallStep:
    """One connected provider in the waterfall chain."""

    provider_id: str
    name: str
    reach: Reach


@dataclass(frozen=True)
class ProviderResult:
    """What one provider step tried and found."""

    provider_id: str
    name: str
    tried: int
    found: int
    credits_spent: float | None = None
    error: str = ""


@dataclass(frozen=True)
class WaterfallOutcome:
    """Combined result of running a multi-provider email waterfall."""

    looked_up: int
    found: int
    not_found: int
    found_rows: list[tuple[int, Prospect]]
    not_found_rows: list[tuple[int, Prospect]]
    steps: list[ProviderResult]
    credits_spent: float | None


type _RowLookup = Callable[
    [Reach, Sequence[ProspectRow]],
    Awaitable[tuple[dict[int, Prospect], int, float | None]],
]


@dataclass(frozen=True)
class WaterfallProvider:
    """Declarative adapter for one email-finder provider in the waterfall."""

    id: str
    name: str
    balance_action: str | None
    lookup: _RowLookup


def _clean_domain(website: str) -> str:
    raw = website.strip()
    if not raw:
        return ""
    host = urlsplit(raw).hostname or "" if "://" in raw else raw.split("/", 1)[0]
    return host.lower().removeprefix("www.").strip()


def _split_name(full_name: str) -> tuple[str, str]:
    cleaned = " ".join(full_name.split())
    if not cleaned:
        return "", ""
    parts = cleaned.split(" ", 1)
    return parts[0], (parts[1] if len(parts) > 1 else "")


def _clean_email(value: object) -> str:
    if not isinstance(value, str):
        return ""
    email = value.strip()
    return email if "@" in email and "." in email.partition("@")[2] else ""


def _status_word(value: object, *, score: object = None) -> str:
    if isinstance(value, str) and value.strip():
        lowered = value.strip().lower()
        if lowered in {"valid", "verified", "deliverable", "accept_all"}:
            return "verified" if lowered != "accept_all" else "accept_all"
        return lowered
    if isinstance(score, int | float) and not isinstance(score, bool) and float(score) >= 80.0:
        return "verified"
    return "unverified"


async def _lookup_hunter(
    reach: Reach, rows: Sequence[ProspectRow]
) -> tuple[dict[int, Prospect], int, float | None]:
    found: dict[int, Prospect] = {}
    tried = 0
    for row in rows:
        person = row.prospect
        domain = _clean_domain(person.website)
        if not person.name.strip() or (not domain and not person.company.strip()):
            continue
        args: dict[str, Any] = {"full_name": person.name.strip()}
        if domain:
            args["domain"] = domain
        else:
            args["company"] = person.company.strip()
        tried += 1
        answer = await reach.apps().run(reach, "Email-Finder", args)
        data = json_object(answer.get("data")) or answer
        email = _clean_email(data.get("email"))
        if email:
            verification = json_object(data.get("verification"))
            status = _status_word(verification.get("status"), score=data.get("score"))
            found[row.row] = replace(person, email=email, email_status=status)
    return found, tried, float(len(found))


async def _lookup_prospeo(
    reach: Reach, rows: Sequence[ProspectRow]
) -> tuple[dict[int, Prospect], int, float | None]:
    found: dict[int, Prospect] = {}
    tried = 0
    for row in rows:
        person = row.prospect
        domain = _clean_domain(person.website)
        args: dict[str, Any] = {}
        if person.name.strip():
            args["full_name"] = person.name.strip()
        if domain:
            args["company_website"] = domain
        elif person.company.strip():
            args["company_name"] = person.company.strip()
        if person.linkedin.strip():
            args["linkedin_url"] = person.linkedin.strip()
        if not args or ("full_name" not in args and "linkedin_url" not in args):
            continue
        if (
            "company_website" not in args
            and "company_name" not in args
            and "linkedin_url" not in args
        ):
            continue
        tried += 1
        answer = await reach.apps().run(reach, "enrich_person", args)
        container = json_object(answer.get("data")) or answer
        person_obj = json_object(container.get("person")) or container
        email_field = person_obj.get("email")
        if isinstance(email_field, dict):
            email_dict = cast(dict[str, Any], email_field)
            email = _clean_email(email_dict.get("email"))
            status = _status_word(email_dict.get("status"))
        else:
            email = _clean_email(email_field)
            status = "unverified"
        if email:
            found[row.row] = replace(person, email=email, email_status=status)
    return found, tried, float(len(found))


async def _lookup_tomba(
    reach: Reach, rows: Sequence[ProspectRow]
) -> tuple[dict[int, Prospect], int, float | None]:
    found: dict[int, Prospect] = {}
    tried = 0
    for row in rows:
        person = row.prospect
        domain = _clean_domain(person.website)
        action: str
        args: dict[str, Any]
        if person.name.strip() and (domain or person.company.strip()):
            action = "EmailFinder"
            first, last = _split_name(person.name)
            args = {"full_name": person.name.strip()}
            if first and last:
                args["first_name"] = first
                args["last_name"] = last
            if domain:
                args["domain"] = domain
            else:
                args["company"] = person.company.strip()
        elif person.linkedin.strip():
            action = "LinkedinFinder"
            args = {"url": person.linkedin.strip()}
        else:
            continue
        tried += 1
        answer = await reach.apps().run(reach, action, args)
        data = json_object(answer.get("data")) or answer
        email = _clean_email(data.get("email"))
        if email:
            verification = json_object(data.get("verification"))
            status = _status_word(verification.get("status"), score=data.get("score"))
            found[row.row] = replace(person, email=email, email_status=status)
    return found, tried, float(len(found))


def _icypeas_email(answer: dict[str, Any]) -> tuple[str, str]:
    item = json_object(answer.get("item"))
    results = json_object(answer.get("results")) or json_object(item.get("results"))
    for container in (answer, item, results, json_object(answer.get("data"))):
        if email := _clean_email(container.get("email")):
            return email, _status_word(container.get("certainty") or container.get("status"))
        emails = json_list(container.get("emails"))
        for entry in emails:
            obj = json_object(entry)
            if email := _clean_email(obj.get("email") or obj.get("address")):
                return email, _status_word(obj.get("certainty") or obj.get("status"))
    return "", ""


async def _lookup_icypeas(
    reach: Reach, rows: Sequence[ProspectRow]
) -> tuple[dict[int, Prospect], int, float | None]:
    found: dict[int, Prospect] = {}
    tried = 0
    for row in rows:
        person = row.prospect
        first, last = _split_name(person.name)
        org = _clean_domain(person.website) or person.company.strip()
        if (not first and not last) or not org:
            continue
        tried += 1
        args: dict[str, Any] = {
            "firstname": first,
            "lastname": last,
            "domainOrCompany": org,
        }
        answer = await reach.apps().run(reach, "emailSearch", args)
        email, status = _icypeas_email(answer)
        if not email:
            item = json_object(answer.get("item"))
            search_id = item.get("_id")
            if isinstance(search_id, str) and search_id:
                polled = await reach.apps().run(
                    reach, "readSearches", {"mode": "single", "id": search_id}
                )
                for entry in json_list(polled.get("items")):
                    email, status = _icypeas_email(json_object(entry))
                    if email:
                        break
        if email:
            found[row.row] = replace(person, email=email, email_status=status or "unverified")
    return found, tried, float(len(found))


async def _lookup_blitz(
    reach: Reach, rows: Sequence[ProspectRow]
) -> tuple[dict[int, Prospect], int, float | None]:
    found: dict[int, Prospect] = {}
    tried = 0
    for row in rows:
        person = row.prospect
        if not person.linkedin.strip():
            continue
        tried += 1
        answer = await reach.apps().run(
            reach, "find_work_email", {"person_linkedin_url": person.linkedin.strip()}
        )
        data = json_object(answer.get("data")) or answer
        email = _clean_email(data.get("email"))
        if not email:
            for entry in json_list(data.get("all_emails")):
                if email := _clean_email(json_object(entry).get("email")):
                    break
        if email:
            found[row.row] = replace(person, email=email, email_status="verified")
    return found, tried, float(len(found))


async def _apollo_by_id(
    reach: Reach, rows: Sequence[ProspectRow]
) -> tuple[dict[int, Prospect], int, float | None]:
    found: dict[int, Prospect] = {}
    tried = 0
    spent = 0.0
    all_reported = True
    for start in range(0, len(rows), apollo_emails.PER_MATCH):
        batch = rows[start : start + apollo_emails.PER_MATCH]
        tried += len(batch)
        matched = await apollo_emails.match_emails(reach, [row.prospect for row in batch])
        if matched.credits is None:
            all_reported = False
        else:
            spent += matched.credits
        for row, entry in zip(batch, matched.found, strict=True):
            if entry.email:
                found[row.row] = replace(
                    entry.person,
                    name=entry.person.name or row.prospect.name,
                    email=entry.email,
                    email_status=entry.status,
                )
    return found, tried, (spent if all_reported else None)


def _apollo_named_details(rows: Sequence[ProspectRow]) -> list[tuple[ProspectRow, dict[str, str]]]:
    candidates: list[tuple[ProspectRow, dict[str, str]]] = []
    for row in rows:
        first, last = _split_name(row.prospect.name)
        domain = _clean_domain(row.prospect.website)
        company = row.prospect.company.strip()
        if not (first and last and (domain or company)):
            continue
        detail: dict[str, str] = {"first_name": first, "last_name": last}
        if domain:
            detail["domain"] = domain
        if company:
            detail["organization_name"] = company
        candidates.append((row, detail))
    return candidates


async def _apollo_by_name(
    reach: Reach, rows: Sequence[ProspectRow]
) -> tuple[dict[int, Prospect], int, float | None]:
    found: dict[int, Prospect] = {}
    tried = 0
    spent = 0.0
    all_reported = True
    candidates = _apollo_named_details(rows)
    for start in range(0, len(candidates), apollo_emails.PER_MATCH):
        chunk = candidates[start : start + apollo_emails.PER_MATCH]
        tried += len(chunk)
        answer = await reach.apollo().call(
            reach,
            "people_bulk_match",
            {"details": [detail for _, detail in chunk], "reveal_personal_emails": False},
        )
        raw_credits = answer.get("credits_consumed")
        if isinstance(raw_credits, int | float) and not isinstance(raw_credits, bool):
            spent += float(raw_credits)
        else:
            all_reported = False
        for (row, _), raw_match in zip(chunk, json_list(answer.get("matches")), strict=False):
            match = json_object(raw_match)
            if email := _clean_email(match.get("email")):
                person = prospect_of(match)
                found[row.row] = replace(
                    person,
                    name=person.name or row.prospect.name,
                    email=email,
                    email_status=_status_word(match.get("email_status")),
                )
    return found, tried, (spent if all_reported else None)


async def _lookup_apollo(
    reach: Reach, rows: Sequence[ProspectRow]
) -> tuple[dict[int, Prospect], int, float | None]:
    with_id = [row for row in rows if row.prospect.apollo_id]
    without_id = [row for row in rows if not row.prospect.apollo_id]
    found_id, tried_id, spent_id = await _apollo_by_id(reach, with_id)
    found_name, tried_name, spent_name = await _apollo_by_name(reach, without_id)
    spent = None if (spent_id is None or spent_name is None) else spent_id + spent_name
    return {**found_id, **found_name}, tried_id + tried_name, spent


PROVIDERS: dict[str, WaterfallProvider] = {
    "hunter": WaterfallProvider("hunter", "Hunter", "Email-Finder", _lookup_hunter),
    "prospeo": WaterfallProvider("prospeo", "Prospeo", "enrich_person", _lookup_prospeo),
    "tomba": WaterfallProvider("tomba", "Tomba", "EmailFinder", _lookup_tomba),
    "icypeas": WaterfallProvider("icypeas", "Icypeas", "emailSearch", _lookup_icypeas),
    "blitz": WaterfallProvider("blitz", "Blitz", "find_work_email", _lookup_blitz),
    "apollo": WaterfallProvider("apollo", "Apollo", None, _lookup_apollo),
}


def plan_waterfall(
    using: Using, *, preferred: Sequence[str] | None = None
) -> tuple[list[WaterfallStep], list[str]]:
    """Resolve connected email-finder providers in waterfall order.

    Returns `(steps, missing_names)` where `missing_names` lists any explicitly requested provider
    ids that are unknown or not currently connected.
    """
    connected: dict[str, Reach] = {}
    for reach in reachable(using):
        provider_id = reach.connection.provider
        if provider_id in PROVIDERS and provider_id not in connected:
            connected[provider_id] = reach

    order = tuple(p.strip().lower() for p in preferred) if preferred else DEFAULT_ORDER
    steps: list[WaterfallStep] = []
    missing: list[str] = []
    seen: set[str] = set()
    for provider_id in order:
        if not provider_id or provider_id in seen:
            continue
        seen.add(provider_id)
        spec = PROVIDERS.get(provider_id)
        reach = connected.get(provider_id)
        if spec is None or reach is None:
            if preferred is not None:
                missing.append(provider_id)
            continue
        steps.append(WaterfallStep(provider_id=spec.id, name=spec.name, reach=reach))
    return steps, missing


async def provider_balance(step: WaterfallStep) -> float | None:
    """Free credit balance read for one waterfall step; None when unsupported or unavailable."""
    spec = PROVIDERS.get(step.provider_id)
    if spec is None:
        return None
    if spec.id == "apollo":
        try:
            return await apollo_emails.credits_left(step.reach)
        except (ProviderError, httpx.HTTPError):
            return None
    app = app_named(spec.id)
    if app is None:
        return None
    return await app_credits.credits_left(step.reach, app, spec.balance_action)


async def run_waterfall(
    rows: Sequence[ProspectRow], steps: Sequence[WaterfallStep]
) -> WaterfallOutcome:
    """Cascade missing rows across `steps` in order, stopping each row as soon as an email is found.

    Rows still missing an email after every step completes cleanly are returned in
    `not_found_rows` with `email_status='not_found'` so subsequent runs are idempotent.
    """
    remaining = list(rows)
    found_rows: list[tuple[int, Prospect]] = []
    results: list[ProviderResult] = []
    total_spent = 0.0
    all_credits_known = True
    any_error = False

    for step in steps:
        if not remaining:
            break
        spec = PROVIDERS.get(step.provider_id)
        if spec is None:
            continue
        try:
            matched, tried, spent = await spec.lookup(step.reach, remaining)
        except (ProviderError, httpx.HTTPError) as error:
            logger.warning("waterfall provider %s failed: %s", step.provider_id, error)
            any_error = True
            all_credits_known = False
            results.append(
                ProviderResult(
                    provider_id=step.provider_id,
                    name=step.name,
                    tried=0,
                    found=0,
                    credits_spent=None,
                    error=str(error),
                )
            )
            continue
        if spent is None:
            all_credits_known = False
        else:
            total_spent += spent
        results.append(
            ProviderResult(
                provider_id=step.provider_id,
                name=step.name,
                tried=tried,
                found=len(matched),
                credits_spent=spent,
            )
        )
        next_remaining: list[ProspectRow] = []
        for row in remaining:
            if (person := matched.get(row.row)) is not None:
                found_rows.append((row.row, person))
            else:
                next_remaining.append(row)
        remaining = next_remaining

    not_found_rows = (
        [(row.row, replace(row.prospect, email="", email_status="not_found")) for row in remaining]
        if not any_error
        else []
    )
    return WaterfallOutcome(
        looked_up=len(rows),
        found=len(found_rows),
        not_found=len(not_found_rows),
        found_rows=found_rows,
        not_found_rows=not_found_rows,
        steps=results,
        credits_spent=total_spent if all_credits_known else None,
    )
