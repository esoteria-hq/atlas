"""End-to-end HubSpot wiring in `run_task`: HubSpot connects through OAuth and routes API calls
to the AutomationBench world, with raw traces exported."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from evals.automationbench.run_task import SUPPORTED, run_task
from evals.automationbench.world import Asked, Task
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

type Json = dict[str, Any]

USER = "agent@company.example.com"


class _HubSpotWorld:
    def __init__(self) -> None:
        self.asked: list[Asked] = []

    def fetch(self, asked: Asked) -> str:
        self.asked.append(asked)
        if asked.url.endswith("/crm/v3/objects/contacts"):
            return json.dumps(
                {
                    "results": [
                        {
                            "id": "101",
                            "email": "ada@acme.test",
                            "firstname": "Ada",
                            "lastname": "Lovelace",
                        }
                    ]
                }
            )
        return json.dumps({"results": []})

    def score(self) -> Json:
        called = any(a.url.endswith("/crm/v3/objects/contacts") for a in self.asked)
        return {
            "partial_credit": float(called),
            "positive_credit": float(called),
            "guard_violations": 0,
            "passed": called,
            "assertions": [],
        }


def test_run_task_connects_hubspot_and_routes_calls_to_world(
    fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    assert "hubspot" in SUPPORTED
    world = _HubSpotWorld()
    task = Task(
        "marketing",
        1008,
        "marketing.hubspot_smoke",
        "Work directly.",
        "List my HubSpot contacts.",
        datetime(2026, 2, 20, 10, tzinfo=UTC),
        ["hubspot"],
        USER,
    )
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {
                "app": "hubspot",
                "action": (
                    "crm_contacts__get-/crm/objects/2026-09/contacts"
                    "_/crm/objects/2026-09-beta/{objectType}"
                ),
                "arguments": {},
            },
            call_id="c1",
        )
    )
    fake_openai.reply("Found Ada Lovelace.")
    trace_path = tmp_path / "hubspot_trace.json"

    outcome = run_task(
        world,
        task,
        model="gpt-6-luna",
        openai=fake_openai.client(),
        with_rules=False,
        limit_seconds=30,
        look_every=0.01,
        quiet_looks=2,
        trace_out=trace_path,
    )

    assert outcome.score["passed"] is True
    assert any(a.url.endswith("/crm/v3/objects/contacts") for a in world.asked)
    assert not [c for c in outcome.calls if c.failed]
    exported = json.loads(trace_path.read_text())
    assert exported["task"]["apps"] == ["hubspot"]
    assert exported["atlas_traces"]["runs"]
    assert exported["atlas_traces"]["trace_calls"]


def test_task_models_file_applies_evaluated_model_and_restores(tmp_path: Path) -> None:
    from atlas import config, paths
    from evals.automationbench.run_task import task_models_file

    before_path = paths.models_file()
    with task_models_file(tmp_path, "gpt-6-luna"):
        assert config.language_model().model == "gpt-6-luna"
        assert config.reviewer_model().model == "gpt-6-luna"
    assert paths.models_file() == before_path


def test_resolve_split_selects_world_and_rejects_mismatched_world(tmp_path: Path) -> None:
    import argparse

    import pytest

    from evals.automationbench.run import combine, resolve_split

    split_file = tmp_path / "splits" / "automationbench-v1.json"
    split_file.parent.mkdir(parents=True)
    split_file.write_text(
        json.dumps(
            {
                "split_sha256": "abc123",
                "splits": {
                    "dev": {
                        "world": "automationbench",
                        "tasks": [{"domain": "sales", "example_id": 501}],
                    },
                    "test_v150": {
                        "world": "automationbench_v150",
                        "tasks": [{"domain": "sales", "example_id": 1129}],
                    },
                },
            }
        )
    )

    args = argparse.Namespace(bench_repo=tmp_path, split="test_v150", split_file=None, world=None)
    world_name, split_name, sha, keys = resolve_split(args)
    assert (world_name, split_name, sha, keys) == (
        "automationbench_v150",
        "test_v150",
        "abc123",
        {("sales", 1129)},
    )

    bad = argparse.Namespace(
        bench_repo=tmp_path,
        split="test_v150",
        split_file=None,
        world="automationbench",
        world_explicit=True,
    )
    with pytest.raises(ValueError, match="requires --world 'automationbench_v150'"):
        resolve_split(bad)

    s1 = tmp_path / "s1.json"
    s2 = tmp_path / "s2.json"
    base: Json = {
        "model": "gpt-6-luna",
        "with_rules": True,
        "world": "automationbench",
        "atlas_commit": "aaa",
        "split": "dev",
        "split_sha256": "abc123",
        "spent_usd": 1.0,
        "cases": [],
    }
    s1.write_text(json.dumps(base))
    s2.write_text(json.dumps({**base, "split": "test"}))
    with pytest.raises(ValueError, match="shard mismatch on split"):
        combine(
            argparse.Namespace(combine=[s1, s2], bench_repo=tmp_path, label="merged", world=None)
        )


def test_calendar_rewrites_user_email_calendar_id_to_primary() -> None:
    import httpx

    from evals.automationbench.google_calendar import GoogleCalendar

    cal = GoogleCalendar(USER)
    encoded = (
        "https://www.googleapis.com/calendar/v3/calendars/"
        "agent%40company.example.com/events?sendUpdates=all"
    )
    asked = cal.asked(httpx.Request("POST", encoded, json={"summary": "Offsite"}))
    assert asked.url == "https://www.googleapis.com/calendar/v3/calendars/primary/events"
    assert asked.params == {"sendUpdates": "all"}

    raw = "https://calendar.googleapis.com/calendar/v3/calendars/AGENT@company.example.com/events"
    assert cal.asked(httpx.Request("GET", raw)).url == (
        "https://calendar.googleapis.com/calendar/v3/calendars/primary/events"
    )

    fb_req = httpx.Request(
        "POST",
        "https://www.googleapis.com/calendar/v3/freeBusy",
        json={"items": [{"id": USER}], "timeMin": "2026-02-20T00:00:00Z"},
    )
    assert cal.asked(fb_req).url == (
        "https://www.googleapis.com/calendar/v3/calendars/primary/events"
    )


def test_infra_waits_mark_outcome_and_budget_defaults_give_headroom() -> None:
    from evals.automationbench.run import build_parser
    from evals.automationbench.run_task import infra_wait_error

    assert infra_wait_error("waiting", "model") is not None
    assert infra_wait_error("waiting", "provider-exhausted") is not None
    assert infra_wait_error("waiting", "plan-limit") is not None
    assert infra_wait_error("completed", None) is None
    assert infra_wait_error("waiting", "answer") is None

    defaults = build_parser("gpt-6-luna").parse_args([])
    assert float(defaults.task_usd) >= 15.0
    assert defaults.task_calls >= 150


def test_world_load_normalizes_naive_current_time_to_utc() -> None:
    import httpx

    from evals.automationbench.world import World

    payload = {
        "task_name": "marketing.naive_time",
        "system": "rules",
        "request": "do it",
        "current_time": "2026-01-27T09:00:00",
        "apps": ["google_calendar"],
        "user_address": USER,
    }
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json=payload))
    world = World("http://bench.test", transport=transport)
    loaded = world.load("marketing", 1008)
    assert loaded.now == datetime(2026, 1, 27, 9, 0, tzinfo=UTC)
