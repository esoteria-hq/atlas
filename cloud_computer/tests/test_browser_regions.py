"""Scoped reads keep rich DOM facts/references, source identity and explicit omissions."""

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from tests.conftest import service_on
from tests.test_browser_pixels import OWNER
from tests.test_working_a_page import ref_of


@pytest.fixture
def service(data_dir: Path) -> Iterator[TestClient]:
    with service_on(data_dir, give_up_after=10) as client:
        yield client


def discover(service: TestClient, pages: str, query: str = "") -> dict[str, object]:
    assert service.post("/tasks/claim", json=OWNER).status_code == 200
    page = service.post(
        "/browser/navigate", json={**OWNER, "url": pages + "/semantic-regions.html" + query}
    )
    assert page.status_code == 200, page.text
    found = service.post("/browser/regions", json=OWNER)
    assert found.status_code == 200, found.text
    return found.json()


def scope(found: dict[str, object], label: str) -> str:
    rows = cast(list[dict[str, Any]], found["regions"])
    assert isinstance(rows, list)
    return next(row["scope_id"] for row in rows if row["label"] == label)


def test_regional_facts_keep_actionable_original_controls_and_reduce_output(
    service: TestClient, pages: str, record_property: Callable[[str, object], None]
) -> None:
    catalog = discover(service, pages)
    target = scope(catalog, "Priority leads")
    read = service.post("/browser/read-region", json={**OWNER, "scope_id": target})
    assert read.status_code == 200, read.text
    snapshot = read.json()["snapshot"]
    for fact in (
        "Priya Nair",
        "Acme",
        "91",
        "Dana Lee",
        "Globex",
        "87",
        "Rosa Chen",
        "Initech",
        "83",
    ):
        assert fact in snapshot
    assert "Archive record" not in snapshot
    full = service.post("/browser/snapshot", json=OWNER).json()
    assert len(snapshot) * 2 < len(full["snapshot"])
    record_property("full_snapshot_chars", len(full["snapshot"]))
    record_property("region_snapshot_chars", len(snapshot))
    record_property("initial_scope_read_calls", 2)
    record_property("full_snapshot_read_calls", 1)
    reviewed = service.post(
        "/browser/click",
        json={**OWNER, "ref": ref_of(read.json(), "button", "Mark priority leads reviewed")},
    )
    assert reviewed.status_code == 200, reviewed.text
    assert "Priority leads reviewed" in reviewed.json()["snapshot"]


def test_region_character_chunks_and_interactive_filter_preserve_omissions(
    service: TestClient, pages: str
) -> None:
    catalog = discover(service, pages)
    target = scope(catalog, "Priority leads")
    first = service.post(
        "/browser/read-region", json={**OWNER, "scope_id": target, "max_chars": 120}
    )
    assert first.status_code == 200, first.text
    assert first.json()["truncated"] is True and first.json()["next_start"] is not None
    text = first.json()["snapshot"]
    next_start = first.json()["next_start"]
    while next_start is not None:
        chunk = service.post(
            "/browser/read-region",
            json={
                **OWNER,
                "scope_id": target,
                "max_chars": 120,
                "start": next_start,
                "revision": first.json()["revision"],
            },
        )
        assert chunk.status_code == 200, chunk.text
        text += chunk.json()["snapshot"]
        next_start = chunk.json()["next_start"]
    assert "Priya Nair" in text and "Rosa Chen" in text
    controls = service.post(
        "/browser/read-region",
        json={**OWNER, "scope_id": scope(catalog, "Lead filters"), "interactive_only": True},
    )
    assert controls.status_code == 200, controls.text
    assert "Apply filters" in controls.json()["snapshot"]
    assert "Minimum score" in controls.json()["snapshot"]
    assert "Retain all three named accounts" not in controls.json()["snapshot"]
    limited = service.post(
        "/browser/read-region", json={**OWNER, "scope_id": target, "max_nodes": 3, "depth": 1}
    )
    assert limited.status_code == 200, limited.text
    assert limited.json()["nodes_limited"] or limited.json()["depth_limited"]


def test_an_identically_replaced_region_cannot_acquire_an_old_scope_id(
    service: TestClient, pages: str
) -> None:
    catalog = discover(service, pages)
    target = scope(catalog, "Priority leads")
    current = service.post("/browser/snapshot", json=OWNER).json()
    changed = service.post(
        "/browser/click",
        json={**OWNER, "ref": ref_of(current, "button", "Replace table with identical copy")},
    )
    assert changed.status_code == 200, changed.text
    stale = service.post("/browser/read-region", json={**OWNER, "scope_id": target})
    assert stale.status_code == 409, stale.text


@pytest.mark.parametrize(
    ("label", "fact", "query"),
    [
        ("Shadow sales facts", "2026-11-15", ""),
        ("Embedded sales facts", "42000", ""),
        ("Embedded sales facts", "42000", "?cross-frame"),
        ("Frame renewal summary", "42000", ""),
        ("Frame renewal summary", "42000", "?cross-frame"),
    ],
)
def test_scoped_reads_retain_existing_open_root_and_frame_facts(
    service: TestClient, pages: str, label: str, fact: str, query: str
) -> None:
    catalog = discover(service, pages, query)
    read = service.post("/browser/read-region", json={**OWNER, "scope_id": scope(catalog, label)})
    assert read.status_code == 200, read.text
    assert fact in read.json()["snapshot"]


def test_a_control_epoch_change_invalidates_region_scopes(service: TestClient, pages: str) -> None:
    catalog = discover(service, pages)
    target = scope(catalog, "Priority leads")
    assert service.post("/screen/take-over", json={"task_id": OWNER["task_id"]}).status_code == 200
    assert service.post("/screen/hand-back", json={"task_id": OWNER["task_id"]}).status_code == 200
    stale = service.post("/browser/read-region", json={**OWNER, "scope_id": target})
    assert stale.status_code == 409, stale.text


def test_discovery_reuses_current_identity_and_reports_a_bounded_catalog(
    service: TestClient, pages: str
) -> None:
    first = discover(service, pages)
    second = service.post("/browser/regions", json=OWNER)
    assert second.status_code == 200, second.text
    assert scope(first, "Priority leads") == scope(second.json(), "Priority leads")
    limited = service.post("/browser/regions", json={**OWNER, "max_regions": 1})
    assert limited.status_code == 200, limited.text
    assert len(limited.json()["regions"]) == 1 and limited.json()["omitted"] > 0
    assert limited.json()["truncated"] is True


def test_changed_region_data_cannot_shift_a_character_continuation_silently(
    service: TestClient, pages: str
) -> None:
    catalog = discover(service, pages)
    target = scope(catalog, "Priority leads")
    first = service.post(
        "/browser/read-region", json={**OWNER, "scope_id": target, "max_chars": 100}
    )
    assert first.status_code == 200, first.text
    page = service.post("/browser/snapshot", json=OWNER).json()
    changed = service.post(
        "/browser/click", json={**OWNER, "ref": ref_of(page, "button", "Change one lead value")}
    )
    assert changed.status_code == 200, changed.text
    stale = service.post(
        "/browser/read-region",
        json={
            **OWNER,
            "scope_id": target,
            "start": first.json()["next_start"],
            "revision": first.json()["revision"],
        },
    )
    assert stale.status_code == 409, stale.text
    current = service.post("/browser/read-region", json={**OWNER, "scope_id": target})
    assert current.status_code == 200, current.text
    assert "Priya Nair updated" in current.json()["snapshot"]


def test_regional_reads_preserve_formatting_on_the_actual_text_nodes(
    service: TestClient, pages: str
) -> None:
    catalog = discover(service, pages)
    read = service.post(
        "/browser/read-region", json={**OWNER, "scope_id": scope(catalog, "Priority leads")}
    )
    assert read.status_code == 200, read.text
    assert "[strikethrough] 83" in read.json()["snapshot"]
    assert "86" in read.json()["snapshot"] and "[strikethrough] 91" not in read.json()["snapshot"]


def test_private_frame_fields_block_regions_without_exposing_values(
    service: TestClient, pages: str, caplog: pytest.LogCaptureFixture
) -> None:
    catalog = discover(service, pages)
    target = scope(catalog, "Priority leads")
    page = service.post("/browser/snapshot", json=OWNER).json()
    protected = service.post(
        "/browser/click",
        json={**OWNER, "ref": ref_of(page, "button", "Reveal private frame field")},
    )
    assert protected.status_code == 409, protected.text
    refused = service.post("/browser/read-region", json={**OWNER, "scope_id": target})
    assert refused.status_code == 409, refused.text
    assert "region-private-729" not in refused.text + protected.text + caplog.text


@pytest.mark.parametrize(
    "invalid",
    [
        {"depth": 33},
        {"max_nodes": 5001},
        {"max_chars": 30001},
        {"start": 1},
        {"selector": "body"},
        {"interactive_only": "false"},
    ],
)
def test_regional_limits_and_revision_requirements_are_typed_before_admission(
    service: TestClient, invalid: dict[str, object]
) -> None:
    refused = service.post("/browser/read-region", json={**OWNER, "scope_id": "unknown", **invalid})
    assert refused.status_code == 422, refused.text


def test_newly_returned_surviving_regions_are_not_evicted_by_spa_churn(
    service: TestClient, pages: str
) -> None:
    discover(service, pages, "?scope-churn")
    catalog = service.post("/browser/regions", json={**OWNER, "max_regions": 50})
    assert catalog.status_code == 200, catalog.text
    original = scope(catalog.json(), "Priority leads")
    for _ in range(3):
        page = service.post("/browser/snapshot", json=OWNER).json()
        changed = service.post(
            "/browser/click",
            json={**OWNER, "ref": ref_of(page, "button", "Replace transient regions")},
        )
        assert changed.status_code == 200, changed.text
        catalog = service.post("/browser/regions", json={**OWNER, "max_regions": 50})
        assert catalog.status_code == 200, catalog.text
        current = scope(catalog.json(), "Priority leads")
        assert current == original
        read = service.post("/browser/read-region", json={**OWNER, "scope_id": current})
        assert read.status_code == 200, read.text
        assert "Priya Nair" in read.json()["snapshot"]


def test_pending_dialog_blocks_regional_reads_without_consuming_old_tree(
    service: TestClient, pages: str
) -> None:
    catalog = discover(service, pages)
    page = service.post("/browser/snapshot", json=OWNER).json()
    clicked = service.post(
        "/browser/click",
        json={**OWNER, "ref": ref_of(page, "button", "Open lead confirmation")},
    )
    assert clicked.status_code == 200, clicked.text
    assert clicked.json()["dialog"]["state"] == "pending"
    for route, extra in (
        ("regions", {}),
        ("read-region", {"scope_id": scope(catalog, "Priority leads")}),
    ):
        refused = service.post("/browser/" + route, json={**OWNER, **extra})
        assert refused.status_code == 400, refused.text
        assert "dialog" in refused.text.lower()
