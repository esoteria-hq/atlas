"""Deterministic regression checks for the proactivity eval corpus and Phase 1-4 invariants."""

from __future__ import annotations

import json
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from atlas import config
from atlas.harness import lessons_note
from atlas.store import attention_budget, db, open_item_health, open_item_stuck, open_items
from evals.proactivity.replay import run_case
from evals.proactivity.scoring import validate_cases
from tests.api.open_item_writes import file_call
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, task_note

CASES_PATH = Path(__file__).resolve().parents[2] / "evals" / "proactivity" / "cases.json"


def _cases_by_id() -> dict[str, dict[str, Any]]:
    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    return {case["id"]: case for case in cases}


def test_proactivity_corpus_validates_and_covers_bringing_levels() -> None:
    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    validate_cases(cases)

    by_id = {case["id"]: case for case in cases}
    assert {
        "eager-standalone-fyi",
        "quiet-optional-webinar-invite",
        "engineering-release-blocker",
    } <= set(by_id)
    assert by_id["eager-standalone-fyi"]["bringing"] == "eager"
    assert by_id["quiet-optional-webinar-invite"]["bringing"] == "quiet"
    assert by_id["engineering-release-blocker"]["bringing"] == "balanced"

    checked = subprocess.run(
        [sys.executable, "-m", "evals.proactivity.run"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert checked.returncode == 0, checked.stderr
    assert f"Validated {len(cases)} replay cases." in checked.stdout


def test_validate_cases_rejects_invalid_bringing_level_and_duplicate_ids() -> None:
    base: dict[str, Any] = {
        "id": "sample",
        "review": "Check review text.",
        "events": [
            {
                "id": "e1",
                "thread": "t1",
                "sender": "teammate@acme.com",
                "subject": "Status",
                "body": "Hello",
                "expected": {"cards": {"min": 0, "max": 0, "categories": []}, "goal": "none"},
            }
        ],
    }
    with pytest.raises(ValueError, match="bringing"):
        validate_cases([{**base, "bringing": "loud"}])
    with pytest.raises(ValueError, match="duplicate"):
        validate_cases([base, base])


def test_replay_applies_eager_bringing_level_for_standalone_fyi(fake_openai: FakeOpenAI) -> None:
    fake_openai.reply("Connected source assessed quietly.")
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "add",
                    "goal_key": "staging-v24-sanity-check",
                    "text": "Sanity check staging deploy v2.4 before 5pm release.",
                    "done_when": "User checked staging v2.4 before 5pm.",
                    "next": "Notify the user that staging v2.4 is ready.",
                    "waiting_on": "user",
                    "check_at": 1791648000,
                    "evidence": "Maya deployed v2.4 to staging for sanity check before 5pm.",
                }
            ),
        )
    )
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Staging v2.4 is live for sanity check",
                "text": (
                    "Maya deployed v2.4 to staging and asked for a sanity check before the 5pm "
                    "release window."
                ),
                "category": "answer",
                "reason": "Helpful heads-up for today's release check.",
            },
        )
    )
    case = _cases_by_id()["eager-standalone-fyi"]
    report = run_case("gpt-5.6-luna", case, upstream=fake_openai, mode="scripted")

    assert report["execution_status"] == "complete"
    assert report["automatic_checks_passed"], report["phases"][0]["problems"]
    assert len(report["phases"][0]["cards"]) == 1
    wake_request = fake_openai.requests[-1]
    assert lessons_note.BAR["eager"] in task_note(wake_request)


def test_replay_applies_quiet_bringing_level_for_optional_invite(fake_openai: FakeOpenAI) -> None:
    fake_openai.reply("Connected source assessed quietly.")
    fake_openai.reply("Staying quiet on an optional webinar invite.")
    case = _cases_by_id()["quiet-optional-webinar-invite"]
    report = run_case("gpt-5.6-luna", case, upstream=fake_openai, mode="scripted")

    assert report["execution_status"] == "complete"
    assert report["automatic_checks_passed"], report["phases"][0]["problems"]
    assert report["phases"][0]["cards"] == []
    wake_request = fake_openai.requests[-1]
    assert lessons_note.BAR["quiet"] in task_note(wake_request)


def test_replay_scores_engineering_release_blocker(fake_openai: FakeOpenAI) -> None:
    fake_openai.reply("Connected source assessed quietly.")
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "add",
                    "goal_key": "release-v24-pipeline-decision",
                    "text": "Decide go/no-go on release v2.4 pipeline failure.",
                    "done_when": "Release v2.4 pipeline decision is given to Maya.",
                    "next": "Get user's go/no-go call.",
                    "waiting_on": "user",
                    "check_at": 1791648000,
                    "evidence": "Maya asked for a go/no-go decision on today's deploy.",
                }
            ),
        )
    )
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Go/no-go needed on v2.4 deploy blocker",
                "text": (
                    "Integration tests failed on v2.4. Maya needs your call on rollback vs fix."
                ),
                "category": "answer",
                "reason": "Direct engineering decision blocking today's release.",
            },
        )
    )
    case = _cases_by_id()["engineering-release-blocker"]
    report = run_case("gpt-5.6-luna", case, upstream=fake_openai, mode="scripted")

    assert report["execution_status"] == "complete"
    assert report["automatic_checks_passed"], report["phases"][0]["problems"]
    assert len(report["phases"][0]["cards"]) == 1


def test_phase1_to_phase4_proactivity_defaults_and_stuck_invariants(isolated_home: Path) -> None:
    rounds = config.proactivity_settings().rounds
    assert (rounds.day_start_hour, rounds.day_end_hour) == (0, 24)

    bal = attention_budget.policy_from_config()
    strict = attention_budget.policy_from_config(strict_override=True)
    eager = attention_budget.policy_from_settings(
        config.proactivity_settings(), config.writing_first(), bringing_level="eager"
    )
    assert (bal.cooldown_scope, bal.unanswered_cooldown_days, bal.declined_cooldown_days) == (
        "category",
        2,
        2,
    )
    assert (
        strict.cooldown_scope,
        strict.unanswered_cooldown_days,
        strict.declined_cooldown_days,
    ) == ("global", 7, 7)
    assert (
        eager.cooldown_scope,
        eager.unanswered_cooldown_days,
        eager.declined_cooldown_days,
    ) == ("category", 0, 0)

    now = 1_791_558_000.0
    with closing(db.connect()) as database:
        item = open_items.add(
            database,
            {
                "goal_key": "regression-stuck-item",
                "text": "Verify staging SSL cert renewal",
                "done_when": "Cert renewed and verified.",
                "waiting_on": "atlas",
                "check_at": now + 3600,
            },
            evidence="Seeded for regression check.",
            task_id="",
            now=now,
        )
        for idx in range(open_item_health.STUCK_CHECK_THRESHOLD):
            open_item_health.record_attempt(
                database,
                item.id,
                summary=f"Check {idx + 1}: cert still pending",
                outcome="no_progress",
                evidence="No change yet.",
                task_id="",
                now=now + idx,
            )
        raised = open_item_stuck.surface_stuck(database, now + 10)
        assert len(raised) == 1
        assert open_item_stuck.surface_stuck(database, now + 20) == []
        open_item_health.record_attempt(
            database,
            item.id,
            summary="Cert renewed",
            outcome="progressed",
            evidence="Verified valid cert.",
            task_id="",
            now=now + 30,
        )
        assert open_item_stuck.surface_stuck(database, now + 40) == []
