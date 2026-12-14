"""The live noise eval scores the tag the user sees and Home's In play, not the work's own card."""

import json
import os
from pathlib import Path
from typing import Any

import pytest

from atlas import config
from atlas.integrations.typesafe import Answers
from evals.noise import live
from evals.noise.live import Scenario, cards_seen, scored
from evals.scorecard.ingestors import ingest_report
from tests.fakes.fake_openai import FakeOpenAI


def _work(card_id: str, category: str, financial: str | None = None) -> dict[str, Any]:
    return {
        "id": card_id,
        "title": "Acme pilot: discovery questions",
        "needs_you": True,
        "category": category,
        "financial": {"category": financial} if financial else None,
    }


def _draft(execution_id: str, category: str, cents: int | None) -> dict[str, Any]:
    return {
        "status": "pending",
        "execution_id": execution_id,
        "category": category,
        "financial": {"amount_cents": cents} if cents is not None else None,
        "body": {"kind": "email", "email": {"body": "Here are the discovery questions."}},
    }


def _seen(cards: list[dict[str, Any]], in_play: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "decisions": [],
        "needs_you": cards,
        "items": [],
        "routines": [],
        "questions": 0,
        "calls": [],
        "in_play": in_play,
    }


SEVENTY_K = Scenario(
    "potential-70k",
    [],
    cards_at_most=1,
    every_card_tagged="grow",
    in_play_cents_at_most={"grow": 7_000_000},
)


def test_a_draft_reads_the_tag_on_the_card_the_user_sees_not_its_works_own_card() -> None:
    cards = cards_seen(
        {"cards": [_work("w1", "answer")]}, {"cards": [_draft("w1", "grow", 7_000_000)]}
    )

    assert cards[0]["tags"] == [{"category": "grow", "amount_cents": 7_000_000}]
    assert cards[0]["draft"] == "Here are the discovery questions."


def test_work_with_no_draft_reads_its_own_cards_money_check() -> None:
    cards = cards_seen({"cards": [_work("w1", "answer", financial="grow")]}, {"cards": []})

    assert cards[0]["tags"] == [{"category": "grow", "amount_cents": None}]


def test_a_card_the_user_sees_tagged_answer_is_a_miss_where_grow_is_expected() -> None:
    cards = cards_seen({"cards": [_work("w1", "grow")]}, {"cards": [_draft("w1", "answer", None)]})
    grow = [{"book": "grow", "currency": "USD", "amount_cents": 7_000_000}]

    assert (
        "a card shows 'answer', 'grow' expected" in scored(SEVENTY_K, _seen(cards, grow))["misses"]
    )


def test_one_deal_counted_twice_in_play_is_noise() -> None:
    cards = cards_seen(
        {"cards": [_work("w1", "answer")]}, {"cards": [_draft("w1", "grow", 7_000_000)]}
    )
    doubled = [{"book": "grow", "currency": "USD", "amount_cents": 14_000_000}]
    once = [{"book": "grow", "currency": "USD", "amount_cents": 7_000_000}]

    assert scored(SEVENTY_K, _seen(cards, doubled))["noise"] == [
        "In play grow 14000000, at most 7000000 expected"
    ]
    assert scored(SEVENTY_K, _seen(cards, once)) == {"misses": [], "noise": []}


def test_a_slack_drafts_words_count_with_the_cards_own() -> None:
    slack = {
        "status": "pending",
        "execution_id": "w1",
        "category": "answer",
        "financial": None,
        "body": {
            "kind": "slack",
            "slack": {"text": "I'll call Dana once I know where the import fix stands."},
        },
    }
    cards = cards_seen({"cards": [_work("w1", "answer")]}, {"cards": [slack]})

    assert "import fix" in cards[0]["draft"]


def test_a_requests_body_counts_with_the_cards_own_words() -> None:
    reply = {
        "status": "pending",
        "execution_id": "w1",
        "category": "answer",
        "financial": None,
        "body": {
            "kind": "request",
            "request": {
                "app": "Google",
                "method_id": "drive.replies.create",
                "http_method": "POST",
                "url": "https://www.googleapis.com/drive/v3/files/proposal/comments/c1/replies",
                "body": '{\n  "content": "Approved: the pricing section is fine."\n}',
            },
        },
    }
    cards = cards_seen({"cards": [_work("w1", "answer")]}, {"cards": [reply]})

    assert "Approved: the pricing section is fine." in cards[0]["draft"]


def test_a_change_that_wakes_atlas_more_often_than_allowed_is_noise() -> None:
    typo = Scenario("doc-typo", [], cards_at_most=1, woke_at_most={"Northwind pilot proposal": 1})
    seen = _seen([], [])
    seen["decisions"] = [
        {"subject": "Northwind pilot proposal", "woke": True},
        {"subject": "Northwind pilot proposal", "woke": True},
    ]

    assert scored(typo, seen)["noise"] == ["woke 2 times for 'Northwind pilot proposal', at most 1"]


def test_noise_live_runs_in_process_with_model_wiring_and_vault_key() -> None:
    class QuietDecider:
        async def decide(self, *args: object, **kwargs: object) -> Answers:
            return Answers({}, {}, "test-decider")

    fake = FakeOpenAI()
    fake.play(lambda _body: ("Nothing needs attention.",))

    previous_home = os.environ.get("ATLAS_HOME")
    previous_vault = os.environ.get("ATLAS_VAULT_KEY")
    previous_model = config.language_model().model
    scenario = Scenario("smoke-empty", [], cards_at_most=0, items_at_most=0)
    result = live.run(
        scenario,
        model="gpt-5.6-luna",
        upstream=fake,
        decider=QuietDecider(),
        quiet_looks=1,
        look_every=0.05,
        longest=15.0,
    )
    assert "error" not in result
    assert result["id"] == "smoke-empty"
    assert result["still_busy"] == 0
    assert result["misses"] == []
    assert result["noise"] == []
    assert result["passed"] is True
    assert result["model"] == "gpt-5.6-luna"
    assert fake.requests
    assert all(req["model"] == "gpt-5.6-luna" for req in fake.requests)
    assert os.environ.get("ATLAS_HOME") == previous_home
    assert os.environ.get("ATLAS_VAULT_KEY") == previous_vault
    assert config.language_model().model == previous_model


def test_noise_live_main_wires_model_creates_results_dir_and_matches_scorecard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded_models: list[str] = []

    def fake_run(
        scenario: Scenario,
        *,
        model: str = "gpt-6-luna",
        **kwargs: Any,
    ) -> dict[str, Any]:
        recorded_models.append(model)
        return {
            "id": scenario.id,
            "model": model,
            "run": "2026-12-14-test",
            "still_busy": 0,
            "misses": [],
            "noise": [],
            "passed": True,
            "seen": _seen([], []),
        }

    monkeypatch.setenv("TYPESAFE_API_KEY", "ts-test-key")
    monkeypatch.setattr(live, "run", fake_run)
    out = tmp_path / "nested" / "results" / "live-test.json"
    code = live.main(
        [
            "--model",
            "gpt-6-luna",
            "--scenario",
            "expected-reply-then-done",
            "--out",
            str(out),
        ]
    )
    assert code == 0
    assert recorded_models == ["gpt-6-luna"]
    assert out.is_file()
    payload = json.loads(out.read_text())
    assert payload["model"] == "gpt-6-luna"
    assert payload["summary"]["passed"] == 1
    metrics = ingest_report("noise_live", out)
    assert metrics.tasks == 1
    assert metrics.runs == 1
    assert metrics.pass_rate == 1.0
    assert metrics.infra_error_rate == 0.0


def test_noise_live_configures_rep_timezone_for_rounds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class QuietDecider:
        async def decide(self, *args: object, **kwargs: object) -> Answers:
            return Answers({}, {}, "test-decider")

    fake = FakeOpenAI()
    fake.play(lambda _body: ("Nothing needs attention.",))
    observed_zones: list[object] = []
    engine_mod = live._load_fixture_engine()
    real_application = engine_mod.application

    def capture_zone(*args: Any, **kwargs: Any) -> Any:
        observed_zones.append(config.rep_timezone())
        return real_application(*args, **kwargs)

    monkeypatch.setattr(engine_mod, "application", capture_zone)
    scenario = Scenario(
        "round-zone-check", [], env={"VERIFY_ROUNDS": "on"}, cards_at_most=0, items_at_most=0
    )
    result = live.run(
        scenario,
        model="gpt-5.6-luna",
        upstream=fake,
        decider=QuietDecider(),
        quiet_looks=1,
        look_every=0.05,
        longest=15.0,
    )
    assert "error" not in result
    assert observed_zones and observed_zones[0] is not None
