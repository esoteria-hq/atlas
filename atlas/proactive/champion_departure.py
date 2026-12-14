"""Reactive champion departure detector and idempotent urgent ExecutionCard raiser.

Links detected hard bounces and departure auto-replies to active Atlas state (Rolodex deals,
active relationships, and open items) and raises one urgent ExecutionCard routed to Needs you ->
Now.
"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import cast

from atlas.proactive.champion_departure_signals import (
    MAIL_SOURCES as MAIL_SOURCES,
)
from atlas.proactive.champion_departure_signals import (
    DepartureSignal as DepartureSignal,
)
from atlas.proactive.champion_departure_signals import (
    ReplacementContact as ReplacementContact,
)
from atlas.proactive.champion_departure_signals import (
    SignalKind as SignalKind,
)
from atlas.proactive.champion_departure_signals import (
    detect_signal as detect_signal,
)
from atlas.store import (
    execution_attention,
    execution_cards,
    notifications,
    observations,
    open_items,
    own_addresses,
    rolodex_pages,
    rolodex_people,
    rolodex_rules,
    sessions,
    tasks,
)
from atlas.store.db import transaction
from atlas.store.rolodex_page_index import IndexedPage
from atlas.store.rolodex_top_block import normal_handle

ORIGIN_PREFIX = "champion_departure:"
_ACTIVE_RELATIONSHIPS = frozenset({"client", "prospect", "partner", "investor", "advisor"})
_EXCLUDED_RELATIONSHIPS = frozenset({"not_needed", "personal"})


@dataclass(frozen=True)
class AffectedContext:
    """Active Atlas context (Rolodex deals, relationship, or open items) tied to a departure."""

    signal: DepartureSignal
    person_name: str
    person_path: str | None
    company_name: str | None
    deals: tuple[rolodex_people.Deal, ...]
    open_items: tuple[open_items.Item, ...]
    relationship: str | None
    scope_key: str


@dataclass(frozen=True)
class AlertResult:
    """Outcome of raising (or deduplicating) a champion departure alert card."""

    task_id: str
    created: bool
    affected: AffectedContext


def _match_affected(
    database: sqlite3.Connection, signal: DepartureSignal
) -> AffectedContext | None:
    """Link `signal` to real active Atlas state; return None for strangers or excluded contacts."""
    email = signal.departed_email.strip().lower()
    person = rolodex_people.page_for_address(email)
    if person is not None:
        if person.top.get("left_out") is not None:
            return None
        relationship = _str_or_none(person.top.get("relationship"))
        if relationship in _EXCLUDED_RELATIONSHIPS:
            return None
    else:
        relationship = None

    deals = _open_deals_for(email, person)
    matched_items = _matching_open_items(database, email, person, signal.departed_name)

    is_active_relationship = relationship in _ACTIVE_RELATIONSHIPS
    is_champion = _is_champion(person) if person is not None else False
    if person is not None and person.top.get("colleague") is True and not (deals or matched_items):
        return None
    if not (deals or matched_items or is_active_relationship or is_champion):
        return None

    person_name = (
        person.name if person is not None else signal.departed_name or email.split("@", 1)[0]
    )
    company_name = _company_name_for(email, person, deals)
    scope_key = _scope_key(deals, matched_items, person)
    return AffectedContext(
        signal=signal,
        person_name=person_name,
        person_path=person.path if person is not None else None,
        company_name=company_name,
        deals=tuple(deals),
        open_items=tuple(matched_items),
        relationship=relationship,
        scope_key=scope_key,
    )


def match_observation(
    database: sqlite3.Connection, observation: observations.Observation
) -> AffectedContext | None:
    """Detect and match a champion departure signal for `observation`, else None."""
    own = own_addresses.of_the_user(database)
    signal = detect_signal(observation, own_addresses=own)
    if signal is None:
        return None
    return _match_affected(database, signal)


def raise_alert_if_matched(
    database: sqlite3.Connection,
    observation: observations.Observation,
    *,
    now: float,
) -> AlertResult | None:
    """Detect, link, and idempotently raise an urgent ExecutionCard for a champion departure."""
    affected = match_observation(database, observation)
    if affected is None:
        return None
    return _raise_alert(database, affected, now=now)


def _raise_alert(
    database: sqlite3.Connection,
    affected: AffectedContext,
    *,
    now: float,
) -> AlertResult:
    """Create one idempotent urgent ExecutionCard for `affected`, or return the existing one."""
    origin_id = f"{ORIGIN_PREFIX}{affected.signal.departed_email}:{affected.scope_key}"
    title = _card_title(affected)
    communication = _card_communication(affected)
    your_move = _card_your_move(affected)
    evidence = _card_evidence(affected)
    open_item_id = affected.open_items[0].id if affected.open_items else None
    category = (
        "grow" if (affected.deals or affected.relationship in {"client", "prospect"}) else "answer"
    )
    category_reason = _category_reason(affected)
    urgent_reason = _urgent_reason(affected)

    with transaction(database):
        existing = database.execute(
            "SELECT task_id FROM execution_cards "
            "WHERE origin_kind='follow' AND origin_id=? LIMIT 1",
            (origin_id,),
        ).fetchone()
        if existing is not None:
            return AlertResult(task_id=str(existing[0]), created=False, affected=affected)
        session_id = uuid.uuid4().hex
        sessions.create_session(database, session_id, source="event", model="", now=now)
        message_id = sessions.add_message(
            database,
            session_id,
            sessions.Message("user", f"{title}\n\n{communication}"),
            now=now,
        )
        task = tasks.written(
            database,
            session_id,
            message_id,
            instruction=title,
            trigger="event",
            toolset="wake_up",
            result=communication,
            now=now,
        )
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id,category,category_reason,communication,your_move,open_item_id,visible,"
            "shown_at) VALUES(?,NULL,?,?,'follow',?,?,?,?,?,?,1,?)",
            (
                task.id,
                title,
                now,
                origin_id,
                category,
                category_reason,
                communication,
                your_move,
                open_item_id,
                now,
            ),
        )
        database.execute(
            "INSERT INTO routine_progress(task_id,progress_json,quiet) VALUES(?, '{}', 0)",
            (task.id,),
        )
        execution_attention.publish(
            database,
            task.id,
            optional=False,
            key=origin_id,
            evidence=evidence,
        )
        notifications.urgent(database, task.id, urgent_reason, now)
        execution_cards.came_or_went(database, task.id)
    return AlertResult(task_id=task.id, created=True, affected=affected)


def _open_deals_for(email: str, person: IndexedPage | None) -> list[rolodex_people.Deal]:
    by_key: dict[str, rolodex_people.Deal] = {}
    person_deals = rolodex_people.deals_of(person.path) if person is not None else []
    for deal in (*person_deals, *rolodex_people.open_crm_deals_at([email])):
        if deal.open:
            by_key.setdefault(deal.key, deal)
    if not by_key:
        for deal in _open_deals_by_domain(email):
            by_key.setdefault(deal.key, deal)
    return sorted(by_key.values(), key=lambda deal: (-(deal.amount or 0.0), deal.key))


def _open_deals_by_domain(email: str) -> list[rolodex_people.Deal]:
    domain = rolodex_rules.company_domain(email)
    if domain is None:
        return []
    company_paths = {
        company.path
        for company in rolodex_pages.listed("company")
        if domain
        in {str(d).strip().lower() for d in cast("list[object]", company.top.get("domains") or [])}
    }
    if not company_paths:
        return []
    return [deal for deal in rolodex_people.deals() if deal.open and deal.company in company_paths]


def _matching_open_items(
    database: sqlite3.Connection,
    email: str,
    person: IndexedPage | None,
    departed_name: str | None,
) -> list[open_items.Item]:
    addresses: set[str] = {email}
    page_refs: set[str] = set()
    full_names: set[str] = set()

    if person is not None:
        page_refs.add(person.path.lower())
        page_refs.add(person.path.removesuffix(".md").lower())
        for handle in cast("list[object]", person.top.get("handles") or []):
            norm = normal_handle(str(handle))
            if "@" in norm:
                addresses.add(norm)
        if person.name.strip():
            full_names.add(person.name.strip().lower())
    elif departed_name and len(departed_name.split()) >= 2:
        full_names.add(departed_name.strip().lower())

    return [
        item
        for item in open_items.open_now(database)
        if item.monitoring == "active" and _item_references(item, addresses, page_refs, full_names)
    ]


def _item_references(
    item: open_items.Item,
    addresses: set[str],
    page_refs: set[str],
    full_names: set[str],
) -> bool:
    try:
        people_list = cast("list[object]", json.loads(item.people_json))
    except ValueError:
        people_list = []
    people_lower = [str(entry).strip().lower() for entry in people_list if isinstance(entry, str)]
    text_lower = item.text.lower()
    sources_lower = item.sources_json.lower()

    for addr in addresses:
        if (
            any(addr in entry for entry in people_lower)
            or addr in text_lower
            or addr in sources_lower
        ):
            return True
    for ref in page_refs:
        if any(ref in entry for entry in people_lower) or ref in sources_lower:
            return True
    for name in full_names:
        if any(name == entry or name in entry for entry in people_lower):
            return True
        if len(name.split()) >= 2 and re.search(rf"\b{re.escape(name)}\b", text_lower):
            return True
    return False


def _is_champion(person: IndexedPage) -> bool:
    labels = [str(label).lower() for label in cast("list[object]", person.top.get("labels") or [])]
    if any("champion" in label for label in labels):
        return True
    title = str(person.top.get("title") or "").lower()
    overview = str(person.top.get("overview") or "").lower()
    if "champion" in title or "champion" in overview:
        return True
    page = rolodex_pages.read(person.path)
    return bool(page is not None and "champion" in page.text.lower())


def _company_name_for(
    email: str, person: IndexedPage | None, deals: Sequence[rolodex_people.Deal]
) -> str | None:
    if deals:
        return deals[0].company_name
    if person is not None:
        company_ref = _str_or_none(person.top.get("company"))
        if company_ref:
            page = rolodex_pages.indexed(f"{company_ref}.md")
            if page is not None:
                return page.name
    domain = rolodex_rules.company_domain(email)
    return rolodex_rules.company_name(domain) if domain else None


def _scope_key(
    deals: Sequence[rolodex_people.Deal],
    items: Sequence[open_items.Item],
    person: IndexedPage | None,
) -> str:
    if deals:
        return deals[0].key
    if items:
        return f"item:{items[0].id}"
    if person is not None:
        return person.path
    return "contact"


def _card_title(affected: AffectedContext) -> str:
    who = affected.person_name
    company = affected.company_name
    deal_suffix = f" ({affected.deals[0].name})" if affected.deals else ""
    if affected.signal.kind == "hard_bounce":
        if company:
            return f"Email to {who} at {company} bounced{deal_suffix}"
        return f"Email to {who} bounced{deal_suffix}"
    if company:
        return f"{who} left {company}{deal_suffix}"
    return f"{who} may have departed{deal_suffix}"


def _card_communication(affected: AffectedContext) -> str:
    signal = affected.signal
    who = f"{affected.person_name} ({signal.departed_email})"
    company_part = f" at {affected.company_name}" if affected.company_name else ""
    if signal.kind == "hard_bounce":
        lead = (
            f"An email to {who}{company_part} permanently bounced, indicating they may have left."
        )
    else:
        lead = f"An automatic reply from {who}{company_part} indicates they have left."

    details: list[str] = [lead]
    if affected.deals:
        deal_lines = ", ".join(_format_deal(deal) for deal in affected.deals[:3])
        details.append(f"Open deal(s) affected: {deal_lines}.")
    if affected.open_items:
        item_lines = "; ".join(item.text for item in affected.open_items[:2])
        details.append(f"Active open item(s): {item_lines}.")
    if signal.replacement and signal.replacement.label():
        details.append(f"Replacement contact mentioned: {signal.replacement.label()}.")
    if signal.evidence:
        details.append(f'Signal: "{signal.evidence}"')
    return " ".join(details)


def _card_your_move(affected: AffectedContext) -> str:
    target = (
        affected.deals[0].name if affected.deals else affected.company_name or affected.person_name
    )
    replacement = affected.signal.replacement
    if replacement and replacement.label():
        return f"Reach out to {replacement.label()} to confirm ownership and keep {target} moving."
    if affected.company_name:
        return (
            f"Verify who now owns {target} and multi-thread to another contact at "
            f"{affected.company_name}."
        )
    return f"Verify who now owns {target} and confirm an alternate contact."


def _card_evidence(affected: AffectedContext) -> list[str]:
    signal = affected.signal
    lines: list[str] = []
    if signal.subject:
        lines.append(f"Email subject: {signal.subject}")
    if signal.evidence:
        lines.append(signal.evidence)
    if signal.replacement and signal.replacement.label():
        lines.append(f"Replacement contact: {signal.replacement.label()}")
    lines.extend(f"Open deal: {_format_deal(deal)}" for deal in affected.deals[:3])
    lines.extend(f"Open item: {item.text}" for item in affected.open_items[:2])
    return lines[:16]


def _category_reason(affected: AffectedContext) -> str:
    if affected.deals:
        return f"Champion departure puts open deal {affected.deals[0].name} at risk."
    if affected.relationship in {"client", "prospect"}:
        return f"Key {affected.relationship} contact {affected.person_name} departed."
    return f"Active contact {affected.person_name} departed."


def _urgent_reason(affected: AffectedContext) -> str:
    scope = (
        affected.deals[0].name if affected.deals else affected.company_name or affected.person_name
    )
    return f"Champion departure detected for {affected.person_name} ({scope})."


def _format_deal(deal: rolodex_people.Deal) -> str:
    parts = [deal.name]
    if deal.stage:
        parts.append(deal.stage)
    if deal.amount is not None:
        currency = deal.currency or "USD"
        parts.append(f"{currency} {deal.amount:,.0f}")
    return " - ".join(parts)


def _str_or_none(value: object) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None
