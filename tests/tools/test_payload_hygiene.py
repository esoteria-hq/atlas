"""Behavior tests for connector payload hygiene at the public cleaning and answered() seams."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from typing import Any

import pytest

from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.tools.payload_hygiene import clean_connector_payload, strip_tracking_url
from atlas.tools.registry import CatalogContext, ToolContext
from atlas.tools.saved import answered


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as opened:
        yield opened


def test_strip_tracking_url_drops_marketing_params_and_keeps_functional_ones() -> None:
    dirty = (
        "https://example.com/deals/42?tab=activity&utm_source=hubspot&utm_medium=email"
        "&fbclid=abc123&_hsenc=p2ANqtz-9&page=2#notes"
    )
    assert strip_tracking_url(dirty) == "https://example.com/deals/42?tab=activity&page=2#notes"


def test_strip_tracking_url_never_mutates_signed_urls() -> None:
    signed = (
        "https://files.example.com/doc.pdf?X-Amz-Signature=deadbeef&utm_source=email&Expires=9999"
    )
    assert strip_tracking_url(signed) == signed


def test_clean_connector_payload_strips_nested_nulls_blanks_and_empty_objects() -> None:
    raw: dict[str, Any] = {
        "results": [
            {
                "id": "deal-1",
                "properties": {
                    "dealname": "Northwind Annual",
                    "amount": 0,
                    "closed": False,
                    "hs_notes": None,
                    "empty_text": "   ",
                    "unused_meta": {},
                    "empty_tags": [],
                    "link": "https://app.example.com/d/1?utm_campaign=q4&id=1",
                },
                "associations": {"contacts": []},
            },
            None,
            {},
        ],
        "next_cursor": None,
        "warnings": [],
    }

    cleaned = clean_connector_payload(raw)

    assert cleaned == {
        "results": [
            {
                "id": "deal-1",
                "properties": {
                    "dealname": "Northwind Annual",
                    "amount": 0,
                    "closed": False,
                    "empty_tags": [],
                    "link": "https://app.example.com/d/1?id=1",
                },
                "associations": {"contacts": []},
            }
        ],
        "next_cursor": None,
        "warnings": [],
    }


def test_clean_connector_payload_preserves_positional_cells_and_empty_lists() -> None:
    xero_row: dict[str, Any] = {"Cells": [{"Value": ""}, {"Value": "30 Sep 26"}]}
    free_busy: dict[str, Any] = {"calendars": {"rowan@example.com": {"busy": []}}}

    assert clean_connector_payload(xero_row) == xero_row
    assert clean_connector_payload(free_busy) == free_busy


def test_answered_cleans_payload_so_sparse_crm_response_fits_within_budget(
    database: sqlite3.Connection,
) -> None:
    context = ToolContext(
        "payload-hygiene-session",
        MemoryStore(),
        database,
        catalog=CatalogContext(offered=frozenset({"Read", "SearchFiles"})),
    )
    bloated = {
        "results": [
            {
                "id": f"contact-{i}",
                "properties": {
                    "email": f"user{i}@example.com",
                    **{f"hs_empty_{j}": None for j in range(30)},
                    **{f"custom_blank_{j}": "" for j in range(15)},
                    "website": f"https://example.com/u/{i}?utm_source=crm&gclid=xyz&view=full",
                },
            }
            for i in range(4)
        ]
    }

    result = answered(context, "hubspot contacts", bloated, chars=900)

    assert "response" in result
    assert "response_cut" not in result
    first = result["response"]["results"][0]
    assert first["properties"] == {
        "email": "user0@example.com",
        "website": "https://example.com/u/0?view=full",
    }
