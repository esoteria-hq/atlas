"""The month's money names where each figure came from (How?'s From) and opens the Rolodex, and
reads the pages cited, once for it, however many figures cite a Rolodex page (live 2026-11-18: a
test profile's engine froze about three minutes at a time, every time the desktop connected,
opening the Rolodex once for each step of research behind each figure)."""

import json
import uuid
from collections.abc import Callable
from contextlib import closing
from datetime import UTC
from typing import Any

import pytest

from atlas.source_refs import SourceRef
from atlas.store import financial, rolodex_page_index
from atlas.store.db import connect
from atlas.store.financial_models import Assessment
from atlas.store.month_worth import month_of
from atlas.store.rolodex_pages import Change, write
from tests.store.test_financial import NOW, prepare

PRIYA = """---
kind: person
name: Priya Shah
handles: [priya@northwind.com]
updated: 2026-10-23
---

Uncertainties: none.
"""


def counted(monkeypatch: pytest.MonkeyPatch, *names: str) -> list[int]:
    """Calls of these functions of the Rolodex's index, together."""
    calls = [0]
    for name in names:
        real: Callable[..., Any] = getattr(rolodex_page_index, name)

        def counting(*args: Any, real: Callable[..., Any] = real, **kwargs: Any) -> Any:
            calls[0] += 1
            return real(*args, **kwargs)

        monkeypatch.setattr(rolodex_page_index, name, counting)
    return calls


def a_figure_from_priyas_page(order: str) -> None:
    """A figure whose research read Priya's Rolodex page, which From names as her page."""
    passage = f"{order} pays 800 USD; direct costs 50 USD."
    with closing(connect()) as database:
        key = prepare(database, order=order)
        request = financial.request(database, key)
        assert request
        session = uuid.uuid4().hex
        assert financial.start(database, key, request["revision"], session, NOW)
        financial.remember(
            database,
            session,
            "read-priya",
            json.dumps({"path": "people/priya-shah.md", "text": f"Renewal: {passage}"}),
            NOW,
            (SourceRef(tool="ReadRolodexFile"),),
        )
        financial.submit(
            database,
            session,
            Assessment.model_validate(
                {
                    "category": "grow",
                    "reason": "An additional independently evidenced order.",
                    "goal": "Deliver the order",
                    "success_condition": "Accepted work earns the fee.",
                    "identity": {"resource": order, "scope": "delivery fee"},
                    "evidence": [{"source": "read-priya", "quote": passage}],
                    "amount": {"unit_amount": "800", "direct_cost": "50", "currency": "USD"},
                }
            ),
            NOW,
        )


def test_the_months_money_opens_the_rolodex_once_however_many_figures_cite_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    write([Change("people/priya-shah.md", PRIYA)], by="atlas", why="reading")
    a_figure_from_priyas_page("order-0")
    opened = counted(monkeypatch, "open_index")
    # Each page read on its own was a third of a look at 400 findings' money (ESO-185).
    pages_read = counted(monkeypatch, "indexed_page", "pages_at")
    month = month_of(None, now=NOW, zone=UTC)

    with closing(connect()) as database:
        one = financial.breakdown(database, month)
    assert [entry["explanation"]["sources"] for entry in one] == [
        ["Priya Shah's page in your Rolodex: " + ("order-0 pays 800 USD; direct costs 50 USD.")]
    ]
    once, read_once = opened[0], pages_read[0]
    for number in range(1, 6):
        a_figure_from_priyas_page(f"order-{number}")
    opened[0] = pages_read[0] = 0

    with closing(connect()) as database:
        many = financial.breakdown(database, month)
    assert len(many) == 6
    assert all(entry["explanation"]["sources"][0].startswith("Priya Shah's page") for entry in many)
    assert opened[0] == once == 1
    assert pages_read[0] == read_once == 1
