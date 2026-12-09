"""P0 cost controls: card valuation toggleable on own keys, low background effort, token counts."""

from contextlib import closing

from pydantic import SecretStr

from atlas import config
from atlas.api import financial
from atlas.store import model_keys
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI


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


def test_background_runs_use_low_effort_while_chat_stays_high(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    efforts = config.language_model().effort
    assert efforts.run == "high"
    assert efforts.background_run == "low"
    assert efforts.memory_upkeep == "low"

    fake_openai.reply("Hello from chat.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Say hello")
    chat_call = next(
        body for body in fake_openai.requests if body.get("reasoning", {}).get("effort") != "none"
    )
    assert chat_call["reasoning"]["effort"] == "high"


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
