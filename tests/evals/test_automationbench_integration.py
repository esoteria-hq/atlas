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
