"""Verification scripts wait for durable source admission and route only to their event."""

import asyncio
import importlib
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

from atlas.api import rounds, tidy_up
from tests.waits import HANG_GUARD


async def _quiet_with_assessment_first(factory: ModuleType) -> None:
    fixture = factory.Fixture()
    fixture.script("quiet", {})
    async with fixture.model.client() as client:
        assessed = await client.responses.create(
            model="fake",
            input=[
                {
                    "role": "user",
                    "content": (
                        "What changed: connection.ready. A connection is ready for assessment"
                    ),
                }
            ],
        )
        assert assessed.output_text == "Connected source assessed quietly."
        changed = await client.responses.create(
            model="fake",
            input=[
                {
                    "role": "user",
                    "content": "What changed: linear.issue · " + fixture.linear.description,
                }
            ],
        )
        assert changed.output_text == "PRIVATE: no useful change; quiet is allowed."


def test_quiet_reply_is_not_consumed_by_an_in_flight_connection_assessment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = Path(__file__).resolve().parents[2]
    monkeypatch.setattr(sys, "path", [str(root / ".claude/skills/verify-atlas"), *sys.path])
    factory = importlib.import_module("productivity-engine")
    asyncio.run(_quiet_with_assessment_first(factory))


def test_fixture_settlement_includes_deferred_bootstrap_and_source_admission() -> None:
    module = (
        Path(__file__).resolve().parents[2] / ".claude/skills/verify-atlas/fixture-settled.mjs"
    ).as_uri()
    script = f"""
import assert from 'node:assert/strict';
import {{ fixtureSettled }} from {module!r};
let state = {{connections:1, observations:0}};
let tasks = [];
globalThis.fetch = async () => ({{ok:true, async json() {{return state;}}}});
const rpc = async (_port, method) => method === 'source.list'
  ? {{connections:[{{pending:0}}]}} : {{tasks}};
const run = {{fixture:'productivity',enginePort:123}};
assert.equal(await fixtureSettled(run,rpc),false,'new connection has not bootstrapped');
state = {{connections:0,observations:1}};
assert.equal(await fixtureSettled(run,rpc),false,'saved observation awaits task admission');
state = {{connections:0,observations:0}};
tasks = [{{status:'running'}}];
assert.equal(await fixtureSettled(run,rpc),false,'admitted task still running');
tasks = [{{status:'waiting'}}];
assert.equal(await fixtureSettled(run,rpc),true,'only rep waiting is settled');
"""
    checked = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        timeout=HANG_GUARD,
    )
    assert checked.returncode == 0, checked.stderr


def test_a_fixture_scenario_takes_json_and_the_computer_control_takes_a_word() -> None:
    module = (
        Path(__file__).resolve().parents[2] / ".claude/skills/verify-atlas/fixture-controls.mjs"
    ).as_uri()
    script = f"""
import assert from 'node:assert/strict';
import {{ scenarioBody }} from {module!r};
assert.deepEqual(scenarioBody(['clock', '{{"minutes": 31}}']), {{scenario: 'clock', minutes: 31}});
assert.deepEqual(scenarioBody(['cards']), {{scenario: 'cards'}});
assert.deepEqual(scenarioBody(['computer', 'sleep']), {{scenario: 'computer', action: 'sleep'}});
assert.deepEqual(scenarioBody(['computer']), {{scenario: 'computer', action: 'state'}});
"""
    checked = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        timeout=HANG_GUARD,
    )
    assert checked.returncode == 0, checked.stderr


def test_the_fixture_clock_runs_as_far_ahead_after_an_engine_restart(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = Path(__file__).resolve().parents[2]
    monkeypatch.setattr(sys, "path", [str(root / ".claude/skills/verify-atlas"), *sys.path])
    factory = importlib.import_module("productivity-engine")
    first = factory.Fixture()
    assert first.ahead.total_seconds() == 0
    first.script("clock", {"minutes": 3})

    again = factory.Fixture()
    assert again.ahead.total_seconds() == 180
    again.script("clock", {"minutes": 0})
    assert factory.Fixture().ahead.total_seconds() == 0


def test_a_fixture_built_in_the_suites_process_leaves_the_engines_rounds_and_tidy_up_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = Path(__file__).resolve().parents[2]
    monkeypatch.setattr(sys, "path", [str(root / ".claude/skills/verify-atlas"), *sys.path])
    factory = importlib.import_module("productivity-engine")

    factory.Fixture()

    morning = rounds._morning_settled  # pyright: ignore[reportPrivateUsage] - the one the fixture swaps
    engines_own = (rounds.Rounds.tick, morning, tidy_up.TidyUp.tick)
    assert [part.__module__ for part in engines_own] == [
        "atlas.api.rounds",
        "atlas.api.rounds",
        "atlas.api.tidy_up",
    ]
