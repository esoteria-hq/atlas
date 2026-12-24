"""Salesforce's 39 bundled sales skills load cleanly, stay gated on the salesforce connector, and
carry Apache-2.0 attribution."""

from __future__ import annotations

import json
from pathlib import Path

from atlas.skills import catalog, security
from atlas.tools import skill_guides

PINNED_COMMIT = "2d7895ac876ce523b3168a08151e0909450d47ab"

EXPECTED_SALESFORCE_SKILLS: tuple[str, ...] = (
    "salesforce-account-context",
    "salesforce-account-plan",
    "salesforce-account-tiering",
    "salesforce-assign-target-to-sdr",
    "salesforce-calendar-events",
    "salesforce-call-follow-up",
    "salesforce-call-prep",
    "salesforce-close-plan",
    "salesforce-customer-health",
    "salesforce-customer-voice",
    "salesforce-daily-briefing",
    "salesforce-deal-advance-gap",
    "salesforce-deal-review",
    "salesforce-deal-signals",
    "salesforce-deal-slip-scenario",
    "salesforce-draft-outreach",
    "salesforce-event-invite-list",
    "salesforce-executive-movement",
    "salesforce-expansion-whitespace",
    "salesforce-find-internal-answer",
    "salesforce-forecast-narrative",
    "salesforce-handle-objection",
    "salesforce-hygiene-check",
    "salesforce-inbox-sweep",
    "salesforce-lead-triage",
    "salesforce-log-activity",
    "salesforce-pipeline-review",
    "salesforce-query-activity-history",
    "salesforce-renewal-radar",
    "salesforce-rep-context",  # allow-word: rep (upstream Salesforce skill slug)
    "salesforce-research-prospect",
    "salesforce-schedule-meeting",
    "salesforce-stakeholder-map",
    "salesforce-summarize-conversation-transcript",
    "salesforce-team-pipeline",
    "salesforce-using-display-widget",
    "salesforce-voice-profile",
    "salesforce-weekly-wrap",
    "salesforce-win-loss-review",
)

CORE_WORKFLOWS: tuple[str, ...] = (
    "salesforce-call-prep",
    "salesforce-deal-review",
    "salesforce-pipeline-review",
    "salesforce-daily-briefing",
    "salesforce-lead-triage",
    "salesforce-draft-outreach",
    "salesforce-forecast-narrative",
    "salesforce-inbox-sweep",
)


def _bundled_by_name() -> dict[str, catalog.Skill]:
    return {s.name: s for s in catalog.catalog() if s.origin == "bundled"}


def test_all_39_salesforce_skills_are_discovered_and_pass_security() -> None:
    assert len(EXPECTED_SALESFORCE_SKILLS) == 39
    bundled = _bundled_by_name()

    missing = [name for name in EXPECTED_SALESFORCE_SKILLS if name not in bundled]
    assert missing == []

    for name in EXPECTED_SALESFORCE_SKILLS:
        skill = bundled[name]
        assert skill.enabled is True, name
        assert skill.problem is None, (name, skill.problem)
        assert skill.directory.name == name
        assert skill.description.strip(), name
        files = {
            member: catalog.read_member(skill.directory, member)
            for member in catalog.members(skill.directory)
        }
        assert security.problem(files, origin="bundled") is None, name
        assert "SKILL.md" in files, name
        assert "LICENSE.txt" in files, name
        assert "SOURCE.json" in files, name


def test_all_39_salesforce_skills_are_gated_on_salesforce_connector() -> None:
    table = skill_guides.connector_skills()
    registered = sorted(name for name, conn in table.items() if conn == "salesforce")
    assert tuple(registered) == EXPECTED_SALESFORCE_SKILLS

    bundled = [s for s in catalog.catalog() if s.origin == "bundled"]

    without_salesforce = {s.name for s in skill_guides.listed(bundled, connected=frozenset())}
    assert set(EXPECTED_SALESFORCE_SKILLS).isdisjoint(without_salesforce)

    with_other_connector = {
        s.name for s in skill_guides.listed(bundled, connected=frozenset({"slack"}))
    }
    assert set(EXPECTED_SALESFORCE_SKILLS).isdisjoint(with_other_connector)

    with_salesforce = {
        s.name for s in skill_guides.listed(bundled, connected=frozenset({"salesforce"}))
    }
    assert set(EXPECTED_SALESFORCE_SKILLS) <= with_salesforce


def test_core_salesforce_workflows_have_valid_descriptions_bodies_and_supporting_files() -> None:
    for name in CORE_WORKFLOWS:
        loaded = catalog.load(name)
        assert loaded["name"] == name
        assert loaded["problem"] is None
        assert len(loaded["description"].strip()) >= 20
        body = catalog.recipe(loaded["content"]).strip()
        assert len(body) >= 200, name

    research = catalog.load("salesforce-research-prospect")
    assert "references/research-workflow.md" in research["files"]
    workflow_ref = catalog.load(
        "salesforce-research-prospect", file_path="references/research-workflow.md"
    )
    assert "Research Prospect Workflow" in workflow_ref["content"]

    widget = catalog.load("salesforce-using-display-widget")
    assert "widget-definition.schema.json" in widget["files"]


def test_salesforce_skills_attribution_and_third_party_notices() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    notices = (repo_root / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    assert "salesforce/salesforce-skills" in notices
    assert PINNED_COMMIT in notices
    assert "Copyright (c) 2026 Salesforce, Inc." in notices
    assert "Apache License 2.0" in notices

    bundled = _bundled_by_name()
    for name in EXPECTED_SALESFORCE_SKILLS:
        folder = bundled[name].directory
        source = json.loads((folder / "SOURCE.json").read_text(encoding="utf-8"))
        assert source["name"] == name
        assert source["sources"][0]["repo"] == "salesforce/salesforce-skills"
        assert source["sources"][0]["revision"] == PINNED_COMMIT
        license_text = (folder / "LICENSE.txt").read_text(encoding="utf-8")
        assert "Apache License" in license_text
        assert "Copyright (c) 2026 Salesforce, Inc." in license_text
