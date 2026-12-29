"""Deterministic regression checks for the proactivity eval corpus and Phase 1-4 invariants."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from atlas.harness import lessons_note
from evals.proactivity.replay import run_case
from tests.api.open_item_writes import file_call
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, task_note

CASES_PATH = Path(__file__).resolve().parents[2] / "evals" / "proactivity" / "cases.json"


def _cases_by_id() -> dict[str, dict[str, Any]]:
    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    return {case["id"]: case for case in cases}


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
