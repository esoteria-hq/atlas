"""Plug-and-play ambient Decision model: TypeSafe Jev when keyed, else an LLM decider on the
user's configured SideModel (or explicit provider override in config.yaml)."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from atlas import config, paths
from atlas.api import ambient_decision, llm_decider
from atlas.connections.reach import Using
from atlas.harness.openai_transport import OpenAITransport
from atlas.integrations.providers import Providers
from atlas.integrations.typesafe import Choice, Noul, TypeSafe
from atlas.side_model import SideModel
from atlas.store import db, observations
from tests.fakes.fake_openai import FakeOpenAI, Hold, Usage
from tests.fakes.side_calls import is_ambient_decision_call, is_side_call

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)


def _now() -> datetime:
    return NOW


@pytest.fixture
def database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[sqlite3.Connection]:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)
    with closing(db.connect()) as conn:
        yield conn


def _side(fake: FakeOpenAI) -> SideModel:
    return SideModel(OpenAITransport(fake.client(), "deepseek-flash"), "low")


def _write_config(text: str) -> None:
    paths.config_file().write_text(text, encoding="utf-8")


def test_decision_model_defaults_and_profile_overrides(database: sqlite3.Connection) -> None:
    default = config.decision_model()
    assert default.provider == "auto"
    assert default.within == 5.0
    assert default.llm_within == 20.0

    _write_config("decision:\n  provider: llm\n  yes_at: 0.4\n  stop_at: 0.8\n  llm_within: 15\n")
    overridden = config.decision_model()
    assert overridden.provider == "llm"
    assert overridden.yes_at == 0.4
    assert overridden.stop_at == 0.8
    assert overridden.llm_within == 15.0

    _write_config("decision:\n  provider: bogus\n")
    with pytest.raises(ValueError, match=r"decision\.provider"):
        config.decision_model()


def test_decider_from_config_selects_provider(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    side = _side(FakeOpenAI())

    assert isinstance(llm_decider.decider_from_config(database, _now, side), llm_decider.LLMDecider)

    monkeypatch.setenv("TYPESAFE_API_KEY", "ts-test-key")
    assert isinstance(llm_decider.decider_from_config(database, _now, side), TypeSafe)

    _write_config("decision:\n  provider: llm\n")
    assert isinstance(llm_decider.decider_from_config(database, _now, side), llm_decider.LLMDecider)

    _write_config("decision:\n  provider: off\n")
    assert llm_decider.decider_from_config(database, _now, side) is None

    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)
    _write_config("decision:\n  provider: typesafe\n")
    assert llm_decider.decider_from_config(database, _now, side) is None


def test_llm_decider_scores_rubric_records_usage_and_is_a_side_call(
    database: sqlite3.Connection,
) -> None:
    fake = FakeOpenAI(side_calls=is_side_call)
    fake.reply(
        {
            "answers": {
                "buyer": {"noul": 0.85},
                "automated": {"noul": 0.05},
                "which_item": {"choice": "item-1"},
            }
        },
        usage=Usage(input_tokens=400, output_tokens=60),
        when=is_ambient_decision_call,
    )
    decider = llm_decider.LLMDecider(_side(fake), database, _now, within=10.0)
    asked = {
        "buyer": Noul("Is this from a buyer?"),
        "automated": Noul("Was this sent by a machine?"),
        "which_item": Choice(
            "Which open item is this about?",
            {"none": "None of them", "item-1": "Acme renewal"},
        ),
    }

    answers = asyncio.run(
        decider.decide("jev-latest", "Email from Priya: let's sign", asked, within=5.0)
    )

    assert answers.yes == {"buyer": 0.85, "automated": 0.05}
    assert answers.picked == {"which_item": "item-1"}
    assert answers.model == "deepseek-flash"
    assert len(fake.side_requests) == 1
    assert len(fake.requests) == 0
    row = database.execute("SELECT task, model, input_tokens, output_tokens FROM usage").fetchone()
    assert row == ("ambient_decision", "deepseek-flash", 400, 60)


def test_llm_decider_rejects_out_of_range_scores_and_honors_timeout(
    database: sqlite3.Connection,
) -> None:
    fake = FakeOpenAI(side_calls=is_side_call)
    fake.reply(
        {"answers": {"buyer": {"noul": 1.5}}},
        when=is_ambient_decision_call,
    )
    decider = llm_decider.LLMDecider(_side(fake), database, _now, within=10.0)

    with pytest.raises(ValueError, match="probability"):
        asyncio.run(decider.decide("jev-latest", "state", {"buyer": Noul("buyer?")}, within=5.0))

    slow_fake = FakeOpenAI(side_calls=is_side_call)
    hold = Hold()
    slow_fake.reply(
        hold,
        {"answers": {"buyer": {"noul": 0.5}}},
        when=is_ambient_decision_call,
    )
    slow_decider = llm_decider.LLMDecider(_side(slow_fake), database, _now, within=0.05)

    with pytest.raises(TimeoutError):
        asyncio.run(
            slow_decider.decide("jev-latest", "state", {"buyer": Noul("buyer?")}, within=0.05)
        )
    hold.release()


def test_ambient_decision_with_llm_decider_leaves_noise_asleep_and_wakes_buyer(
    database: sqlite3.Connection,
) -> None:
    fake = FakeOpenAI(side_calls=is_side_call)

    def answer_noise(body: dict[str, Any]) -> bool:
        return is_ambient_decision_call(body) and "Weekly newsletter" in str(body["input"])

    def answer_buyer(body: dict[str, Any]) -> bool:
        return is_ambient_decision_call(body) and "ready to sign $50k" in str(body["input"])

    all_yes_zero = {name: {"noul": 0.05} for name in ambient_decision.YES}
    all_stop_zero = {name: {"noul": 0.05} for name in ambient_decision.STOP}
    fake.reply(
        {
            "answers": {
                **all_yes_zero,
                **all_stop_zero,
                "automated": {"noul": 0.95},
                "nothing_to_act_on": {"noul": 0.95},
                "which_item": {"choice": "none"},
            }
        },
        when=answer_noise,
    )
    fake.reply(
        {
            "answers": {
                **all_yes_zero,
                **all_stop_zero,
                "buyer": {"noul": 0.9},
                "money": {"noul": 0.85},
                "which_item": {"choice": "none"},
            }
        },
        when=answer_buyer,
    )
    decider = llm_decider.LLMDecider(_side(fake), database, _now, within=10.0)
    using = Using(database, Providers(), _now)
    noise = observations.Observation(
        "mail.changed",
        "conn-1",
        "msg-noise",
        "msg-noise",
        NOW.timestamp(),
        {"message": {"subject": "Weekly newsletter", "text": "10 tips this week"}},
    )
    buyer = observations.Observation(
        "mail.changed",
        "conn-1",
        "msg-buyer",
        "msg-buyer",
        NOW.timestamp(),
        {"message": {"subject": "Contract", "text": "We are ready to sign $50k today"}},
    )
    observations.receive(database, noise, NOW.timestamp())
    observations.receive(database, buyer, NOW.timestamp())

    asyncio.run(ambient_decision.check(using, decider, [noise, buyer]))

    stages = dict(database.execute("SELECT resource, stage FROM proactive_observations").fetchall())
    assert stages == {"msg-noise": "cancelled", "msg-buyer": "pending"}
    decisions = {
        row[0]: (row[1], json.loads(row[2]), row[3])
        for row in database.execute(
            "SELECT o.resource, d.woke, d.scores_json, d.model "
            "FROM ambient_decisions d JOIN proactive_observations o ON o.id = d.observation_id"
        ).fetchall()
    }
    assert decisions["msg-noise"][0] == 0
    assert decisions["msg-buyer"][0] == 1
    assert decisions["msg-buyer"][1]["buyer"] == 0.9
    assert decisions["msg-buyer"][2] == "deepseek-flash"
