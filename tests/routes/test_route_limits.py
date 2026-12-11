"""Shared provider doors bound each profile's entries without evicting owned routes."""

import json
from pathlib import Path
from typing import Any

import pytest

from atlas.routes.broker import MOST_ROUTES
from tests.routes.test_route_broker import (
    ANNA,
    GMAIL_DOOR,
    LINEAR_DOOR,
    ROUTE,
    SLACK_DOOR,
    broker,
    registry,
)

pytestmark = pytest.mark.anyio


def _fill(tmp_path: Path, provider: str, profile: str, *, renewing: bool = False) -> None:
    broker(tmp_path)
    document = registry(tmp_path)
    entries: list[dict[str, Any]] = [
        {"profile": profile, "connection_id": f"existing-{index}", "route": ROUTE}
        for index in range(MOST_ROUTES)
    ]
    if provider == "gmail":
        accounts = {f"existing-{index}@acme.com": entry for index, entry in enumerate(entries)}
        if renewing:
            accounts["anna@acme.com"] = accounts.pop("existing-0@acme.com")
        document["shared_events"] = {"gmail": {"route": GMAIL_DOOR, "accounts": accounts}}
    elif provider == "slack":
        for index, entry in enumerate(entries):
            entry.update(
                workspace_id="T1",
                user_id="U1" if renewing and index == 0 else f"{profile}-U{index}",
                channel_ids=["C1"],
            )
        document["slack_events"] = {SLACK_DOOR: entries}
    else:
        for index, entry in enumerate(entries):
            entry["user_id"] = "u-anna" if renewing and index == 0 else f"u-{index}"
        document["shared_events"] = {
            "linear": {"route": LINEAR_DOOR, "accounts": {"org-1": entries}}
        }
    (tmp_path / "gateway-registry.json").write_text(json.dumps(document))


def _request(provider: str, connection: str = "new") -> dict[str, Any]:
    token = "anna-google" if provider == "gmail" else f"anna-{provider}"
    return {"op": provider, "connection_id": connection, "route": ROUTE, "token": token}


@pytest.mark.parametrize("provider", ["gmail", "slack", "linear"])
async def test_a_shared_door_refuses_more_than_one_profiles_allowance(
    tmp_path: Path, provider: str
) -> None:
    _fill(tmp_path, provider, "anna")
    before = (tmp_path / "gateway-registry.json").read_bytes()

    answer = await broker(tmp_path).answer(ANNA, _request(provider))

    assert "error" in answer
    assert (tmp_path / "gateway-registry.json").read_bytes() == before


@pytest.mark.parametrize("provider", ["gmail", "slack", "linear"])
async def test_a_shared_door_can_refresh_an_existing_entry_at_capacity(
    tmp_path: Path, provider: str
) -> None:
    _fill(tmp_path, provider, "anna", renewing=True)

    answer = await broker(tmp_path).answer(ANNA, _request(provider, "existing-0"))

    assert "error" not in answer


@pytest.mark.parametrize("provider", ["gmail", "slack", "linear"])
async def test_a_shared_doors_allowance_is_per_profile(tmp_path: Path, provider: str) -> None:
    _fill(tmp_path, provider, "bob")

    answer = await broker(tmp_path).answer(ANNA, _request(provider))

    assert "error" not in answer


@pytest.mark.parametrize("provider", ["gmail", "slack", "linear"])
async def test_forgetting_a_shared_entry_frees_one_place(tmp_path: Path, provider: str) -> None:
    _fill(tmp_path, provider, "anna")
    routes = broker(tmp_path)
    await routes.answer(ANNA, {"op": "forget", "connection_id": "existing-0"})

    answer = await routes.answer(ANNA, _request(provider))

    assert "error" not in answer
