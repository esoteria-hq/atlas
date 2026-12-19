"""Integration tests for Topic-Forget and Forget everything across `HARNESS_STATE.json`."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing

import pytest

from atlas.memory import continual_harness, forget
from atlas.store import db

NOW = 1_765_641_600.0


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(db.connect()) as conn:
        yield conn


def test_topic_forget_purges_active_and_archived_harness_entries(
    database: sqlite3.Connection,
) -> None:
    continual_harness.commit_refinement(
        database,
        trigger="seed_forget",
        rationale="Add entries spanning forgotten and kept topics",
        expected_outcome="Seeded",
        edits=[
            continual_harness.HarnessEdit(
                action="create",
                kind="harness_note",
                id="acme_active",
                title="Acme merger workflow",
                content="Check Acme merger legal folder before sending drafts.",
                scope="global",
                target="tool:drive",
            ),
            continual_harness.HarnessEdit(
                action="create",
                kind="voice_rule",
                id="acme_archived",
                title="Old Acme merger tone",
                content="Keep Acme merger updates brief.",
                scope="archived",
                target="draft:email",
            ),
            continual_harness.HarnessEdit(
                action="create",
                kind="harness_note",
                id="unrelated_keep",
                title="HubSpot pipeline B",
                content="Use pipeline B for Contract Sent deals.",
                scope="global",
                target="tool:hubspot",
            ),
        ],
        now=NOW,
    )

    forgetting = forget.Forgetting(("Acme merger",))
    assert "HARNESS_STATE.json" in forget.still_holding(forgetting)

    forget.purge(forgetting, now=NOW + 10)

    assert "HARNESS_STATE.json" not in forget.still_holding(forgetting)
    assert forget.still_holding(forgetting) == []
    remaining = continual_harness.load_state()
    assert "acme_active" not in remaining.entries["harness_note"]
    assert "acme_archived" not in remaining.entries["voice_rule"]
    assert "unrelated_keep" in remaining.entries["harness_note"]

    snapshot = continual_harness.state_path().read_text(encoding="utf-8")
    forget.purge(forgetting, now=NOW + 20)
    assert continual_harness.state_path().read_text(encoding="utf-8") == snapshot


def test_topic_forget_fails_closed_on_corrupt_harness_state() -> None:
    continual_harness.state_path().parent.mkdir(parents=True, exist_ok=True)
    continual_harness.state_path().write_text("corrupt{json", encoding="utf-8")
    forgetting = forget.Forgetting(("Project Orion",))
    assert "HARNESS_STATE.json" in forget.still_holding(forgetting)


def test_forget_all_removes_harness_state_and_reports_held(
    database: sqlite3.Connection,
) -> None:
    continual_harness.commit_refinement(
        database,
        trigger="seed_all",
        rationale="Add single entry in HARNESS_STATE.json",
        expected_outcome="Seeded",
        edits=[
            continual_harness.HarnessEdit(
                action="create",
                kind="skill_overlay",
                id="renewal_cols",
                title="Renewal report columns",
                content="Include close date column.",
                scope="candidate",
                target="skill:renewal-report",
            )
        ],
        now=NOW,
    )
    assert continual_harness.state_path().exists()

    assert forget.forget_all() is True
    assert not continual_harness.state_path().exists()
    assert continual_harness.load_state() == continual_harness.HarnessState()
    assert forget.forget_all() is False
