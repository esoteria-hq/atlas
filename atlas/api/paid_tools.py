"""Compose paid web-tool reservations without giving leaf clients access to the task store."""

import sqlite3
from datetime import date

from atlas import config
from atlas.integrations.tavily import Tavily, WebAdmission
from atlas.store import allowances, research_charges
from atlas.store.db import transaction


def account_web(web: Tavily, database: sqlite3.Connection) -> None:
    """Charge Tavily's credits as web retrieval and, when it searches through Perplexity, each
    Perplexity search as one web search."""

    def admit(credits: int) -> WebAdmission:
        policy = config.execution_policy()
        dated = date.fromisoformat(policy.tavily_credit_date)
        if dated > date.today():  # noqa: TID251 - written before the clock rule
            raise ValueError("Tavily credit rates need a valid effective date.")
        price = research_charges.UnitPrice(dated, policy.tavily_credit_usd)
        return _admitted(database, "tavily", "web_retrieval", credits, price)

    def admit_search(requests: int) -> WebAdmission:
        policy = config.execution_policy()
        price = research_charges.UnitPrice(
            date.fromisoformat(policy.perplexity_price_date), policy.perplexity_search_usd
        )
        return _admitted(database, "perplexity", "web_search", requests, price)

    web.account(admit)
    if web.searcher is not None:
        web.searcher.account(admit_search)


def _admitted(
    database: sqlite3.Connection,
    provider: str,
    operation: str,
    units: int,
    price: research_charges.UnitPrice,
) -> WebAdmission:
    with transaction(database):
        reservation = allowances.reserve(
            units * price.usd_per_unit, profile=database, kind="paid_tool"
        )
        assert reservation is not None
        research_charges.record(
            reservation, provider, "profile-server-key", operation, units, price
        )

    def settle(used: float | None) -> None:
        known = int(used) if used is not None and used.is_integer() else None
        research_charges.settle(reservation, known, price, units)

    return WebAdmission(settle, price.usd_per_unit, price.dated.isoformat())
