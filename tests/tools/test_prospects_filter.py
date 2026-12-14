"""Tests for `FilterProspectList`: pre-enrichment ICP gating before spending credits."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest

from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.store.left_out import leave_out
from atlas.store.prospects import Prospect, list_rows, make_list
from atlas.tools import prospects_filter
from atlas.tools.registry import ToolContext
from atlas.tools.services import StructuredRequest
from atlas.tools.tool_context import ServiceContext
from tests.fakes.fake_typesafe import FakeTypeSafe

type Json = dict[str, Any]


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as db:
        yield db


def _seed_list(database: sqlite3.Connection) -> str:
    people = [
        Prospect(
            name="Maya Lin",
            title="VP of Sales",
            company="Acme Cloud",
            website="acmecloud.io",
            place="San Francisco, US",
        ),
        Prospect(
            name="Tom Novak",
            title="Office Manager",
            company="Local Bakery",
            website="localbakery.example",
            place="Austin, US",
        ),
        Prospect(
            name="Elena Rossi",
            title="Head of Revenue Operations",
            company="Northstar SaaS",
            website="northstarsaas.com",
            place="New York, US",
        ),
    ]
    made = make_list(
        database,
        name="Outbound Q3",
        ask="B2B SaaS sales leaders",
        source="apollo",
        search={},
        people=people,
        session_id=None,
        now=100.0,
    )
    return made.list.id


def _context(database: sqlite3.Connection, *, side_ask: Any = None) -> ToolContext:
    return ToolContext(
        "sess-filter",
        MemoryStore(),
        database,
        clock=lambda: datetime(2026, 6, 1, 12, 0, tzinfo=UTC),
        services=ServiceContext(side_ask=side_ask),
    )


def test_filter_uses_typesafe_jev_drops_non_icp_rows_and_reports_credit_savings(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    list_id = _seed_list(database)
    fake_jev = FakeTypeSafe(yes={"row_1": 0.91, "row_2": 0.08, "row_3": 0.84})
    monkeypatch.setattr(prospects_filter, "typesafe_from_config", lambda: fake_jev)

    raw = asyncio.run(
        prospects_filter.filter_prospect_list(
            {"list": list_id, "icp": "VP or Head of Sales/RevOps at B2B SaaS companies"},
            _context(database),
        )
    )
    result: Json = json.loads(raw)

    assert result["list_id"] == list_id
    assert result["dry_run"] is False
    assert result["model"] == "jev-fake"
    assert (result["evaluated"], result["kept"], result["dropped"]) == (3, 2, 1)
    assert result["estimated_credits_saved"] == 1
    assert result["savings_pct"] == 33.3
    assert [r["row"] for r in result["kept_rows"]] == [1, 3]
    assert [r["row"] for r in result["dropped_rows"]] == [2]
    assert len(fake_jev.states) == 1
    kept = list_rows(database, list_id, kept=True, limit=-1).rows
    assert [row.row for row in kept] == [1, 3]
    dropped = list_rows(database, list_id, kept=False, limit=-1).rows
    assert [row.row for row in dropped] == [2]


def test_filter_dry_run_previews_drops_without_modifying_list(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    list_id = _seed_list(database)
    fake_jev = FakeTypeSafe(yes={"row_1": 0.88, "row_2": 0.10, "row_3": 0.20})
    monkeypatch.setattr(prospects_filter, "typesafe_from_config", lambda: fake_jev)

    raw = asyncio.run(
        prospects_filter.filter_prospect_list(
            {"list": list_id, "icp": "VP of Sales only", "dry_run": True},
            _context(database),
        )
    )
    result: Json = json.loads(raw)

    assert result["dry_run"] is True
    assert (result["kept"], result["dropped"]) == (1, 2)
    assert result["estimated_credits_saved"] == 2
    assert result["savings_pct"] == 66.7
    kept = list_rows(database, list_id, kept=True, limit=-1).rows
    assert [row.row for row in kept] == [1, 2, 3]


def test_filter_falls_back_to_side_ask_when_typesafe_is_unkeyed(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    list_id = _seed_list(database)
    monkeypatch.setattr(prospects_filter, "typesafe_from_config", lambda: None)
    seen: list[StructuredRequest] = []

    async def fake_side_ask(request: StructuredRequest) -> tuple[str, str]:
        seen.append(request)
        payload = {
            "decisions": [
                {"row": 1, "keep": True, "reason": "VP of Sales at B2B cloud company."},
                {"row": 2, "keep": False, "reason": "Local bakery office manager, not SaaS."},
                {"row": 3, "keep": True, "reason": "Head of RevOps at SaaS company."},
            ]
        }
        return json.dumps(payload), "gpt-5-mini"

    raw = asyncio.run(
        prospects_filter.filter_prospect_list(
            {"list": list_id, "icp": "Sales and RevOps leaders at SaaS companies"},
            _context(database, side_ask=fake_side_ask),
        )
    )
    result: Json = json.loads(raw)

    assert len(seen) == 1
    assert seen[0].schema_name == "icp_filter_batch"
    assert result["model"] == "gpt-5-mini"
    assert (result["kept"], result["dropped"]) == (2, 1)
    assert result["dropped_rows"][0]["reason"] == "Local bakery office manager, not SaaS."
    kept = list_rows(database, list_id, kept=True, limit=-1).rows
    assert [row.row for row in kept] == [1, 3]


def test_filter_drops_left_out_people_before_evaluation(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    list_id = _seed_list(database)
    leave_out(database, name="Maya Lin", company="Acme Cloud", now=200.0)
    fake_jev = FakeTypeSafe(yes={"row_2": 0.12, "row_3": 0.90})
    monkeypatch.setattr(prospects_filter, "typesafe_from_config", lambda: fake_jev)

    raw = asyncio.run(
        prospects_filter.filter_prospect_list(
            {"list": list_id, "icp": "SaaS leaders"},
            _context(database),
        )
    )
    result: Json = json.loads(raw)

    assert result["left_out"] == 1
    assert (result["evaluated"], result["kept"], result["dropped"]) == (2, 1, 1)
    assert "Maya Lin" not in fake_jev.states[0]
    kept = list_rows(database, list_id, kept=True, limit=-1).rows
    assert [row.row for row in kept] == [3]


def test_filter_returns_error_when_no_evaluator_is_available(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    list_id = _seed_list(database)
    monkeypatch.setattr(prospects_filter, "typesafe_from_config", lambda: None)

    raw = asyncio.run(
        prospects_filter.filter_prospect_list(
            {"list": list_id, "icp": "SaaS leaders"},
            _context(database, side_ask=None),
        )
    )
    result: Json = json.loads(raw)

    assert "error" in result
    kept = list_rows(database, list_id, kept=True, limit=-1).rows
    assert [row.row for row in kept] == [1, 2, 3]
