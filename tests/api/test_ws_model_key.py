"""Settings › Language through the engine."""

import base64
import json
import time
from collections.abc import Iterator
from contextlib import closing
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from atlas import config, paths
from atlas.api import routine_descriptions
from atlas.harness import own_model, titles
from atlas.harness.compression_text import SUMMARIZER_INSTRUCTIONS as SUMMARIZER
from atlas.store import model_keys, model_spend, routines
from atlas.store.db import connect
from atlas.store.routine_descriptions import MOST_TRIES
from tests.api.keyless_engine import keyless_engine
from tests.api.loop_passes import Passes
from tests.api.rpc import Rpc, RpcError
from tests.api.test_model_holds import held, held_now
from tests.api.test_ws_compression import long_session
from tests.fakes.clock import MovableClock
from tests.fakes.fake_model_providers import HIGH_DEMAND, FakeProviders, Quota, ToolUse
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import until

CLAUDE_KEY = "sk-ant-api03-the-users-own-key"
GEMINI_KEY = "AIzaSy-the-users-own-gemini-key"


@pytest.fixture(autouse=True)
def vault_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())


@pytest.fixture
def app_options(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.setattr(routine_descriptions, "LOOK_EVERY", 0.05)
    return {"run_briefs": False}


@pytest.fixture
def providers() -> Iterator[FakeProviders]:
    fake = FakeProviders(keys={CLAUDE_KEY})
    own_model.use_http(fake)
    yield fake
    own_model.use_http(None)


def _save(rpc: Rpc, key: str) -> dict[str, object]:
    return rpc.call(
        "model_key.save", {"provider": "anthropic", "model": "claude-sonnet-5-5", "key": key}
    )


def test_settings_offers_each_provider_and_runs_on_atlass_key_until_one_is_saved(
    rpc: Rpc,
) -> None:
    shown = rpc.call("model_key.get", {})

    assert shown["use"] == "atlas-key" and shown["provider"] is None
    assert [each["shown"] for each in shown["providers"]] == [
        "OpenAI",
        "Anthropic",
        "OpenRouter",
        "DeepSeek",
        "Kimi",
        "Gemini",
        "Your model server",
    ]
    offered = {each["name"]: each for each in shown["providers"]}
    assert offered["deepseek"]["models"] == ["deepseek-flash", "deepseek-v4-pro"]
    assert offered["deepseek"]["keys_page"] == "https://platform.deepseek.com/api_keys"
    assert offered["kimi"]["models"] == ["kimi-k3.1-pro", "kimi-k3.1-pro-highspeed", "kimi-k3"]
    assert offered["kimi"]["keys_page"] == "https://platform.kimi.ai/console/api-keys"
    assert offered["gemini"]["models"] == [
        "gemini-3.5-flash-lite",
        "gemini-3.8-flash",
        "gemini-4-hydrogen",
    ]
    assert offered["gemini"]["keys_page"] == "https://aistudio.google.com/apikey"
    assert offered["gemini"]["free_tier"] and not offered["kimi"]["free_tier"]


def test_what_atlas_reads_goes_to_the_company_behind_atlass_own_model_until_a_key_is_saved(
    rpc: Rpc, providers: FakeProviders
) -> None:
    configured = config.model_api(config.language_model().model)

    [on_atlas] = rpc.call("model_key.get", {})["recipients"]
    on_key = _save(rpc, CLAUDE_KEY)["recipients"]
    [removed] = rpc.call("model_key.remove", {})["recipients"]

    assert on_atlas["name"] == configured and on_atlas["runs_atlas"]
    assert on_key == [
        {
            "name": "anthropic",
            "shown": "Anthropic",
            "gets": "Everything Atlas reads, to do the work",
            "runs_atlas": True,
            "google_data": "allowed",
            "opt_out_url": None,
        }
    ]
    assert removed == on_atlas


def test_a_deepseek_key_deepseek_refuses_is_said_plainly_and_kept_nowhere(
    rpc: Rpc, providers: FakeProviders
) -> None:
    with pytest.raises(RpcError, match="DeepSeek refused that key. Check you copied all of it"):
        rpc.call(
            "model_key.save",
            {"provider": "deepseek", "model": "deepseek-flash", "key": "sk-a-revoked-deepseek-key"},
        )

    assert providers.checks == ["api.deepseek.com/models"]
    assert rpc.call("model_key.get", {})["provider"] is None


def test_a_gemini_key_google_refuses_is_said_plainly_and_kept_nowhere(
    rpc: Rpc, providers: FakeProviders
) -> None:
    with pytest.raises(RpcError, match="Gemini refused that key. Check you copied all of it"):
        rpc.call(
            "model_key.save",
            {"provider": "gemini", "model": "gemini-3.8-flash", "key": "AIza-a-deleted-key"},
        )

    assert providers.checks == ["generativelanguage.googleapis.com/v1beta/models"]
    assert rpc.call("model_key.get", {})["provider"] is None


def test_a_gemini_key_is_checked_in_its_header_never_in_the_address(
    rpc: Rpc, providers: FakeProviders
) -> None:
    providers.keys.add(GEMINI_KEY)

    saved = rpc.call(
        "model_key.save", {"provider": "gemini", "model": "gemini-3.8-flash", "key": GEMINI_KEY}
    )

    assert saved["use"] == "own-key" and saved["provider"] == "gemini"
    assert providers.checks == ["generativelanguage.googleapis.com/v1beta/models"]
    assert GEMINI_KEY not in json.dumps(providers.addresses)


@pytest.mark.parametrize(
    ("provider", "key", "first", "then"),
    [
        ("openai", "sk-proj-the-users-own-key", "gpt-6-luna", "gpt-5.6-luna"),
        ("anthropic", CLAUDE_KEY, "claude-sonnet-5-5", "claude-haiku-5-5"),
        ("openrouter", "sk-or-v1-the-users-key", "anthropic/claude-sonnet-5.5", "openai/gpt-6"),
        ("deepseek", "sk-the-users-deepseek-key", "deepseek-flash", "deepseek-v4-pro"),
        ("kimi", "sk-the-users-kimi-key", "kimi-k3.1-pro", "kimi-k3"),
        ("gemini", GEMINI_KEY, "gemini-3.8-flash", "gemini-3.5-flash-lite"),
    ],
)
def test_changing_only_the_model_keeps_the_saved_key_and_checks_it_again(
    rpc: Rpc, providers: FakeProviders, provider: str, key: str, first: str, then: str
) -> None:
    providers.keys.add(key)
    rpc.call("model_key.save", {"provider": provider, "model": first, "key": key})

    saved = rpc.call("model_key.save", {"provider": provider, "model": then, "key": None})

    assert (saved["use"], saved["provider"], saved["model"]) == ("own-key", provider, then)
    assert len(providers.checks) == 2, "the saved key is checked again with the new model"
    with closing(connect()) as database:
        opened = model_keys.opened(database)
    assert opened is not None and opened.key.get_secret_value() == key


def test_a_saved_key_the_provider_now_refuses_isnt_kept_for_another_model(
    rpc: Rpc, providers: FakeProviders
) -> None:
    _save_gemini(rpc, providers)
    providers.keys.clear()

    with pytest.raises(RpcError, match="Gemini refused that key"):
        rpc.call(
            "model_key.save",
            {"provider": "gemini", "model": "gemini-3.5-flash-lite", "key": None},
        )

    assert rpc.call("model_key.get", {})["model"] == "gemini-3.8-flash"


def test_changing_the_provider_asks_for_that_providers_key(
    rpc: Rpc, providers: FakeProviders
) -> None:
    _save_gemini(rpc, providers)

    with pytest.raises(RpcError, match="Paste your Anthropic key"):
        rpc.call(
            "model_key.save",
            {"provider": "anthropic", "model": "claude-sonnet-5-5", "key": None},
        )

    shown = rpc.call("model_key.get", {})
    assert (shown["provider"], shown["model"]) == ("gemini", "gemini-3.8-flash")
    assert all("anthropic" not in check for check in providers.checks)


def test_with_no_key_saved_one_must_be_pasted(rpc: Rpc, providers: FakeProviders) -> None:
    with pytest.raises(RpcError, match="Paste your Gemini key"):
        rpc.call("model_key.save", {"provider": "gemini", "model": "gemini-3.8-flash", "key": None})

    assert providers.checks == []


def test_a_gemini_key_google_cant_be_asked_about_is_kept_nowhere(
    rpc: Rpc, providers: FakeProviders
) -> None:
    providers.unreachable.add("generativelanguage.googleapis.com")

    with pytest.raises(RpcError, match="Atlas couldn't reach Gemini to check the key"):
        rpc.call(
            "model_key.save", {"provider": "gemini", "model": "gemini-3.8-flash", "key": GEMINI_KEY}
        )

    assert rpc.call("model_key.get", {})["provider"] is None


def test_a_key_the_provider_takes_is_kept_and_never_answered_back(
    rpc: Rpc, providers: FakeProviders
) -> None:
    saved = _save(rpc, CLAUDE_KEY)

    assert saved["use"] == "own-key" and saved["model"] == "claude-sonnet-5-5"
    assert providers.checks == ["api.anthropic.com/v1/models"]
    assert CLAUDE_KEY not in json.dumps([saved, rpc.call("model_key.get", {})])


def test_a_key_the_provider_refuses_is_said_plainly_and_kept_nowhere(
    rpc: Rpc, providers: FakeProviders
) -> None:
    with pytest.raises(RpcError, match="Anthropic refused that key. Check you copied all of it"):
        _save(rpc, "sk-ant-api03-a-revoked-key")

    assert rpc.call("model_key.get", {})["use"] == "atlas-key"


def test_a_working_key_pasted_with_spaces_around_it_is_checked_and_kept_without_them(
    rpc: Rpc, providers: FakeProviders
) -> None:
    saved = _save(rpc, f"  {CLAUDE_KEY}\n")

    assert saved["use"] == "own-key"
    with closing(connect()) as database:
        opened = model_keys.opened(database)
    assert opened is not None and opened.key.get_secret_value() == CLAUDE_KEY


def test_a_model_name_too_long_is_said_plainly(rpc: Rpc, providers: FakeProviders) -> None:
    with pytest.raises(RpcError, match="That model name is too long"):
        rpc.call("model_key.save", {"provider": "anthropic", "model": "m" * 201, "key": CLAUDE_KEY})


@pytest.mark.parametrize("model", ["claude-sonnet\n-5-5", "claude\tsonnet", "claude\x00sonnet"])
def test_a_model_name_with_a_line_break_or_control_character_is_said_plainly(
    rpc: Rpc, providers: FakeProviders, model: str
) -> None:
    with pytest.raises(RpcError, match="A model name can't hold a line break or tab"):
        rpc.call("model_key.save", {"provider": "anthropic", "model": model, "key": CLAUDE_KEY})

    assert rpc.call("model_key.get", {})["provider"] is None
    assert providers.requests == []


def _own_key_plan(client: TestClient) -> None:
    with client.websocket_connect("/ws", headers={"x-atlas-plan": "own-key"}) as socket:
        Rpc(socket).call("model_key.get", {})


def _named(session_id: str) -> tuple[str] | None:
    with closing(connect()) as database:
        return database.execute(
            "SELECT title FROM sessions WHERE id = ? AND title_source = 'llm'", (session_id,)
        ).fetchone()


def test_a_chat_held_for_want_of_a_key_is_named_once_its_run_carries_on(
    client: TestClient, rpc: Rpc, providers: FakeProviders
) -> None:
    _own_key_plan(client)
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Who renews first?")
    held(rpc, session_id)
    unnamed_while_held = _named(session_id)

    providers.reply("Acme renews first.")
    _save(rpc, CLAUDE_KEY)
    later = rpc.events_until_complete(session_id=session_id)[-1]["payload"]

    assert unnamed_while_held is None
    assert (later["status"], later["text"]) == ("complete", "Acme renews first.")
    assert until(lambda: _named(session_id)) == ("Pilot outcome",)


def test_saving_a_key_ends_the_wait_for_one_at_once(
    monkeypatch: pytest.MonkeyPatch, providers: FakeProviders
) -> None:
    with keyless_engine(monkeypatch) as rpc:
        session_id = rpc.call("session.create")["session_id"]
        rpc.submit(session_id, "Who renews first?")
        raised = rpc.call("model.health")["problem"]
        providers.reply("Acme renews first.")

        _save(rpc, CLAUDE_KEY)

        problem = rpc.call("model.health")["problem"]
        later = rpc.events_until_complete(session_id=session_id)[-1]["payload"]

    assert raised is not None and problem is None
    assert (later["status"], later["text"]) == ("complete", "Acme renews first.")


def test_a_guest_held_at_their_allowance_who_pays_for_the_own_key_plan_goes_on_on_their_key(
    client: TestClient,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    providers: FakeProviders,
) -> None:
    config.save_model_allowance(used_up=True)
    session_id = rpc.call("session.create")["session_id"]
    first = rpc.submit(session_id, "Who renews first?")[-1]["payload"]
    held(rpc, session_id)

    providers.reply("Acme renews first, on your own key.")
    _own_key_plan(client)
    config.save_model_allowance(used_up=False)
    _save(rpc, CLAUDE_KEY)
    later = rpc.events_until_complete(session_id=session_id)[-1]["payload"]

    assert (first["reason"], first["held"]) == ("allowance_used", True)
    assert (later["status"], later["text"]) == ("complete", "Acme renews first, on your own key.")
    until(lambda: not held_now(rpc))
    assert rpc.call("model.health")["problem"] is None
    assert fake_openai.requests == []


def test_calls_on_the_users_key_never_count_toward_a_free_weeks_allowance(
    rpc: Rpc, fake_openai: FakeOpenAI, providers: FakeProviders
) -> None:
    _save(rpc, CLAUDE_KEY)
    config.save_model_allowance(used_up=True)
    providers.reply("Acme renews first.")
    session_id = rpc.call("session.create")["session_id"]

    done = rpc.submit(session_id, "Who renews first?")[-1]["payload"]

    with closing(connect()) as database:
        until(lambda: database.execute("SELECT 1 FROM usage WHERE task = 'title'").fetchone())
        calls = database.execute("SELECT COUNT(*) FROM usage").fetchone()[0]
        spent = model_spend.spent_since(database, 0)
    assert (done["status"], done["text"]) == ("complete", "Acme renews first.")
    assert calls >= 2 and spent == 0
    assert fake_openai.requests == []


def test_a_routine_left_undescribed_for_want_of_a_key_is_described_once_one_is_saved(
    client: TestClient, rpc: Rpc, providers: FakeProviders, monkeypatch: pytest.MonkeyPatch
) -> None:
    _own_key_plan(client)
    with closing(connect()) as database:
        routines.save(
            database,
            routine_id="digest",
            name="Digest",
            instruction="Sum up the unread mail from real people.",
            schedule="0 9 * * *",
            timezone="UTC",
            enabled=True,
            next_at=1_900_000_000.0,
            now=0,
            trigger_json=json.dumps({"kind": "schedule", "cron": "0 9 * * *"}),
        )
    passes = Passes(monkeypatch, "atlas.api.routine_descriptions.describe_waiting")
    for _ in range(MOST_TRIES + 1):
        passes.wait()
    providers.side_reply = json.dumps({"description": "Sums up your unread mail."})

    _save(rpc, CLAUDE_KEY)

    with closing(connect()) as database:
        described = until(
            lambda: database.execute(
                "SELECT description FROM routines WHERE id = 'digest' AND description IS NOT NULL"
            ).fetchone()
        )
    assert described == ("Sums up your unread mail.",)


def _settled(rpc: Rpc, task_id: str) -> dict[str, Any] | None:
    [task] = rpc.call("task.list", {"task_id": task_id})["tasks"]
    return task if task["status"] in {"waiting", "failed", "completed"} else None


def _save_gemini(rpc: Rpc, providers: FakeProviders) -> None:
    providers.keys.add(GEMINI_KEY)
    rpc.call(
        "model_key.save", {"provider": "gemini", "model": "gemini-3.8-flash", "key": GEMINI_KEY}
    )


def test_the_chat_answers_on_the_users_gemini_key(
    rpc: Rpc, fake_openai: FakeOpenAI, providers: FakeProviders
) -> None:
    _save_gemini(rpc, providers)
    providers.reply("Acme renews first, on your Gemini key.")

    events = rpc.submit(rpc.call("session.create")["session_id"], "Who renews first?")

    assert "Acme renews first, on your Gemini key." in json.dumps(events)
    assert any(headers["x-goog-api-key"] == GEMINI_KEY for headers, _ in providers.requests)
    assert fake_openai.requests == []


def test_a_chat_whose_free_gemini_allowance_is_used_up_today_waits_for_midnight(
    rpc: Rpc, fake_openai: FakeOpenAI, providers: FakeProviders
) -> None:
    _save_gemini(rpc, providers)
    providers.fail(Quota("day"))

    session = rpc.call("session.create")["session_id"]

    done = rpc.submit(session, "Who renews first?")[-1]["payload"]

    assert done["status"] == "yielded"
    assert fake_openai.requests == []
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (task["status"], task["wait_reason"]) == ("waiting", "plan-limit")
    waits = task["plan_limit"]
    assert waits["plan"] == "your Gemini key"
    assert waits["said"].startswith(
        "Your free Gemini allowance for gemini-3.8-flash is used up for today. It renews at"
        " midnight Pacific time"
    )
    # Trying again before the allowance renews can't work.
    assert waits["goes_on_at"] == waits["resets_at"]
    renews = datetime.fromtimestamp(waits["resets_at"], ZoneInfo("America/Los_Angeles"))
    assert (renews.hour, renews.minute) == (0, 0)


def _title_tries(session: str) -> int:
    with closing(connect()) as database:
        return database.execute(
            "SELECT title_tries FROM sessions WHERE id = ?", (session,)
        ).fetchone()[0]


def test_a_chat_on_a_busy_gemini_model_tries_it_once_more_and_its_title_only_once(
    rpc: Rpc,
    providers: FakeProviders,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(titles, "RETRY_WAITS", (0.0, 0.0, 0.0))
    _save_gemini(rpc, providers)
    providers.busy.add(GEMINI_KEY)
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Who renews first?")
    clock.now += timedelta(seconds=6)
    rpc.events_until_complete()

    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (task["status"], task["wait_reason"]) == ("waiting", "provider-exhausted")
    until(lambda: _title_tries(session) >= 1)
    time.sleep(0.3)
    turns = [body for _, body in providers.requests if "tools" in body]
    side = [body for _, body in providers.requests if "tools" not in body]
    assert (len(turns), len(side)) == (2, 1), "Google counts every 503 against the day"


def test_a_summary_for_compression_on_a_busy_gemini_model_is_asked_once_a_try(
    rpc: Rpc, fake_openai: FakeOpenAI, providers: FakeProviders
) -> None:
    session = long_session(fake_openai, rpc)
    _save_gemini(rpc, providers)
    providers.busy.add(GEMINI_KEY)

    rpc.submit(session, "And Globex?")

    summaries = [body for _, body in providers.requests if _instructions(body) == SUMMARIZER]
    assert len(summaries) == 1


def test_a_closing_call_on_a_busy_gemini_model_is_asked_once(
    rpc: Rpc, providers: FakeProviders
) -> None:
    paths.config_file().write_text("execution:\n  iterations: 1\n")
    _save_gemini(rpc, providers)
    providers.reply(ToolUse("SearchPastChats", {"query": "Acme"}))
    for _ in range(3):
        providers.fail(HIGH_DEMAND)
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Research Acme")

    closing_calls = [
        body
        for _, body in providers.requests
        if body.get("toolConfig") == {"functionCallingConfig": {"mode": "NONE"}}
    ]
    assert len(closing_calls) == 1


def _instructions(body: dict[str, Any]) -> str:
    return "".join(part["text"] for part in body.get("systemInstruction", {}).get("parts", []))


def test_a_chat_on_a_busy_anthropic_model_on_the_users_key_still_gets_its_six_tries(
    rpc: Rpc, providers: FakeProviders, clock: MovableClock
) -> None:
    _save(rpc, CLAUDE_KEY)
    for _ in range(6):
        providers.fail(529)
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Who renews first?")
    for wait in (5, 10, 20, 40, 80):
        clock.now += timedelta(seconds=wait + 1)
        rpc.events_until_complete()

    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (task["status"], task["wait_reason"]) == ("waiting", "provider-exhausted")
    assert len([body for _, body in providers.requests if "tools" in body]) == 6


def test_a_routines_run_when_the_free_gemini_allowance_is_used_up_waits_for_it_to_renew(
    rpc: Rpc, providers: FakeProviders
) -> None:
    _save_gemini(rpc, providers)
    routine = rpc.call(
        "routine.save",
        {
            "name": "Shipping",
            "instruction": "Check shipping changes",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1"},
        },
    )["routine"]["id"]
    providers.fail(Quota("day"))

    task_id = rpc.call("routine.run", {"routine_id": routine})["task_id"]

    waiting = until(lambda: _settled(rpc, task_id))
    assert (waiting["status"], waiting["wait_reason"]) == ("waiting", "plan-limit")


def test_the_chat_answers_on_the_users_key_once_saved_and_on_atlass_once_removed(
    rpc: Rpc, fake_openai: FakeOpenAI, providers: FakeProviders
) -> None:
    _save(rpc, CLAUDE_KEY)
    providers.reply("Acme renews first, on your own key.")
    session_id = rpc.call("session.create")["session_id"]

    events = rpc.submit(session_id, "Who renews first?")

    assert "Acme renews first, on your own key." in json.dumps(events)
    assert any(headers["x-api-key"] == CLAUDE_KEY for headers, _ in providers.requests)
    assert fake_openai.requests == []
    assert rpc.call("model_key.remove", {})["use"] == "atlas-key"


def test_every_call_on_the_users_key_is_counted_under_their_model(
    rpc: Rpc, providers: FakeProviders
) -> None:
    _save(rpc, CLAUDE_KEY)
    providers.reply("Acme renews first.")

    rpc.submit(rpc.call("session.create")["session_id"], "Who renews first?")

    with closing(connect()) as database:
        title = until(
            lambda: database.execute("SELECT model FROM usage WHERE task = 'title'").fetchone()
        )
        models = {row[0] for row in database.execute("SELECT model FROM usage")}
    assert title == ("claude-haiku-5-5",) and models == {"claude-sonnet-5-5", "claude-haiku-5-5"}


def test_on_the_own_key_plan_the_gateway_names_atlas_waits_for_the_users_key(
    client: TestClient, fake_openai: FakeOpenAI
) -> None:
    with client.websocket_connect("/ws", headers={"x-atlas-plan": "own-key"}) as socket:
        rpc = Rpc(socket)
        shown = rpc.call("model_key.get", {})
        events = rpc.submit(rpc.call("session.create")["session_id"], "Who renews first?")
        health = rpc.call("model.health", {})

    assert health["fix"] == "yours" and "Add one in Settings › Language" in health["problem"]
    assert shown["use"] == "needs-key" and shown["plan"] == "own-key"
    assert "Add one in Settings › Language" in json.dumps(events, ensure_ascii=False)
    assert fake_openai.requests == []


def test_a_chat_held_for_the_users_key_says_so_and_one_held_on_atlass_doesnt(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with client.websocket_connect("/ws", headers={"x-atlas-plan": "own-key"}) as socket:
        own = Rpc(socket)
        on_own_key = own.submit(own.call("session.create")["session_id"], "Who renews first?")[-1]
    with client.websocket_connect("/ws", headers={"x-atlas-plan": "atlas-key"}) as socket:
        full = Rpc(socket)
        fake_openai.fail(401)
        on_atlas_key = full.submit(full.call("session.create")["session_id"], "Who renews?")[-1]

    assert (on_own_key["payload"]["held"], on_own_key["payload"]["reason"]) == (True, "your_key")
    assert (on_atlas_key["payload"]["held"], on_atlas_key["payload"]["reason"]) == (
        True,
        "model_off",
    )


def test_on_the_own_key_plan_a_saved_key_that_wont_open_is_the_users_to_fix(
    client: TestClient, providers: FakeProviders
) -> None:
    with client.websocket_connect("/ws", headers={"x-atlas-plan": "own-key"}) as socket:
        rpc = Rpc(socket)
        _save(rpc, CLAUDE_KEY)
        with closing(connect()) as database:
            database.execute("UPDATE own_model_key SET sealed = ?", (bytes(40),))
            database.commit()
        rpc.submit(rpc.call("session.create")["session_id"], "Who renews first?")
        health = rpc.call("model.health", {})

    assert health["fix"] == "yours" and "Save it again in Settings › Language" in health["problem"]


def test_a_plan_named_without_the_token_is_not_the_gateways_word(
    rpc: Rpc, browser: TestClient
) -> None:
    browser.get("/oauth/callback?code=c&state=forged", headers={"x-atlas-plan": "own-key"})

    assert rpc.call("model_key.get", {})["plan"] is None


def _keyless(monkeypatch: pytest.MonkeyPatch, plan: str | None) -> dict[str, Any]:
    with keyless_engine(monkeypatch, plan) as rpc:
        done = rpc.submit(rpc.call("session.create")["session_id"], "Who renews first?")[-1]
        return {
            "shown": rpc.call("model_key.get", {}),
            "done": done["payload"],
            "health": rpc.call("model.health", {}),
        }


def test_with_no_gateway_and_no_key_the_user_is_told_to_add_a_key_or_choose_a_subscription(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    said = _keyless(monkeypatch, None)

    words = (
        "Atlas has no AI to run on yet. Add your own AI key, or choose your Claude or ChatGPT"
        " subscription, in Settings › Language."
    )
    assert said["shown"]["use"] == "needs-key" and said["shown"]["plan"] is None
    assert (said["done"]["held"], said["done"]["reason"]) == (True, "your_key")
    assert said["health"]["problem"] == words and said["health"]["fix"] == "yours"
    assert said["shown"]["recipients"] == []


def test_on_atlass_plan_with_no_key_on_the_server_it_is_still_esoterias_to_fix(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    said = _keyless(monkeypatch, "atlas-key")

    assert said["shown"]["use"] == "atlas-key" and said["shown"]["plan"] == "atlas-key"
    assert (said["done"]["held"], said["done"]["reason"]) == (True, "model_off")
    assert said["health"]["fix"] == "ours"
    assert said["health"]["problem"] == (
        "Atlas's model isn't set up on its server yet. That's on our side, not something you did."
    )


def test_with_no_model_configured_health_reports_no_model_before_any_chat_is_sent(
    monkeypatch: pytest.MonkeyPatch, providers: FakeProviders
) -> None:
    with keyless_engine(monkeypatch) as rpc:
        before = rpc.call("model.health", {})
        _save(rpc, CLAUDE_KEY)
        after = rpc.call("model.health", {})

    assert before["kind"] == "no_model"
    assert before["fix"] == "yours"
    assert before["problem"] is not None
    assert after["problem"] is None
    assert after["kind"] is None
