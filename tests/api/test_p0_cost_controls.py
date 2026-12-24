"""P0 cost controls: card valuation toggleable on own keys, low background effort, token counts."""

from contextlib import closing
from pathlib import Path

import pytest
import yaml
from pydantic import SecretStr

from atlas import config, paths
from atlas.api import financial
from atlas.store import model_keys
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.side_calls import is_side_call
from tests.waits import until


def test_card_valuation_defaults_on_for_own_key_and_subscription_and_toggles_via_bringing(
    rpc: Rpc, clock: MovableClock
) -> None:
    now = clock().timestamp()
    with closing(connect()) as database:
        assert financial.valuation_enabled(database) is True
        model_keys.save(database, "openai", "gpt-5.4", SecretStr("sk-test-1234567890"), now=now)
        assert financial.valuation_enabled(database) is True
        model_keys.choose_subscription(database, "claude", now=now)
        assert financial.valuation_enabled(database) is True

    page = rpc.call("bringing.read")
    assert page["card_valuation"] is True

    turned_off = rpc.call("bringing.set_card_valuation", {"enabled": False})
    assert turned_off["card_valuation"] is False
    with closing(connect()) as database:
        assert financial.valuation_enabled(database) is False

    turned_on = rpc.call("bringing.set_card_valuation", {"enabled": True})
    assert turned_on["card_valuation"] is True
    with closing(connect()) as database:
        assert financial.valuation_enabled(database) is True


def test_background_runs_default_to_medium_effort_independent_of_chat_effort(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    efforts = config.language_model().effort
    assert efforts.run == "high"
    assert efforts.background_run == "medium"
    assert efforts.subagent_run == "medium"
    assert efforts.memory_upkeep == "low"

    fake_openai.reply("Hello from chat.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Say hello")
    chat_call = next(body for body in fake_openai.requests if not is_side_call(body))
    assert chat_call["reasoning"]["effort"] == "high"

    routine = rpc.call(
        "routine.save",
        {
            "name": "Shipping",
            "instruction": "Check shipping changes",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
        },
    )["routine"]

    before_default_bg = len(fake_openai.requests)
    fake_openai.reply(ToolCall("UpdateRoutineProgress", {"action": "update", "quiet": True}))
    fake_openai.reply("Nothing changed.")
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    until(lambda: rpc.call("task.list", {"task_id": task_id})["tasks"][0]["status"] == "completed")
    default_bg = next(
        body for body in fake_openai.requests[before_default_bg:] if not is_side_call(body)
    )
    assert default_bg["reasoning"]["effort"] == "medium"

    rpc.call("model_key.set_effort", {"effort": "high"})
    rpc.call("model_key.save_background", {"mode": "inherit", "effort": "low"})
    before_low_bg = len(fake_openai.requests)
    fake_openai.reply(ToolCall("UpdateRoutineProgress", {"action": "update", "quiet": True}))
    fake_openai.reply("Nothing changed.")
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    until(lambda: rpc.call("task.list", {"task_id": task_id})["tasks"][0]["status"] == "completed")
    low_bg = next(body for body in fake_openai.requests[before_low_bg:] if not is_side_call(body))
    assert low_bg["reasoning"]["effort"] == "low"


def test_models_yaml_background_and_subagent_defaults_step_down_on_deepseek_and_kimi() -> None:
    real_models = Path(__file__).resolve().parents[2] / "config" / "models.yaml"
    raw = yaml.safe_load(real_models.read_text(encoding="utf-8"))
    effort = raw["llm"]["effort"]
    assert effort["background_run"] == "medium"
    assert effort["subagent_run"] == "medium"
    for model_name in ("deepseek-flash", "kimi-k3.1-pro", "kimi-k3.1-pro-highspeed", "kimi-k3"):
        assert effort["models"][model_name]["background_run"] == "low"
        assert effort["models"][model_name]["subagent_run"] == "low"


def test_cost_read_includes_recorded_token_totals(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    fake_openai.reply("Checked your usage.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "How many tokens did this take?")
    task_id = rpc.call("task.list")["tasks"][0]["id"]

    for_task = rpc.call("cost.read", {"task_id": task_id})
    assert for_task["input_tokens"] > 0
    assert for_task["output_tokens"] > 0

    overall = rpc.call("cost.read", {})
    assert overall["input_tokens"] >= for_task["input_tokens"]
    assert overall["output_tokens"] >= for_task["output_tokens"]


def test_compose_uses_low_effort_and_brief_thinking_nudge_while_chat_stays_high(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply("[to read]\nThursday works.")
    rpc.call(
        "compose.submit",
        {
            "instruction": "What day works?",
            "screen": {"app": "Google Chrome", "title": "Inbox - Gmail"},
        },
    )
    rpc.events_until_complete()
    compose_call = fake_openai.requests[-1]
    assert compose_call["reasoning"]["effort"] == "low"
    assert (
        "Keep your thinking brief and go straight to the answer or the first needed lookup."
        in compose_call["instructions"]
    )

    efforts = config.language_model().effort
    assert efforts.run == "high"
    assert efforts.compose == "low"

    before_chat = len(fake_openai.requests)
    fake_openai.reply("Hello from chat.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Say hello")
    chat_call = next(
        body
        for body in fake_openai.requests[before_chat:]
        if body.get("reasoning", {}).get("effort") != "none"
    )
    assert chat_call["reasoning"]["effort"] == "high"


def test_compose_effort_respects_per_model_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = yaml.safe_load(paths.models_file().read_text(encoding="utf-8"))
    model_name = raw["llm"]["model"]
    raw["llm"]["effort"].setdefault("models", {}).setdefault(model_name, {})["compose"] = "medium"
    custom = tmp_path / "models.yaml"
    custom.write_text(yaml.safe_dump(raw), encoding="utf-8")
    monkeypatch.setattr(paths, "models_file", lambda: custom)

    assert config.language_model().effort.compose == "medium"
