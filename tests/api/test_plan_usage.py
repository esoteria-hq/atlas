"""`model_key.usage`: what is left of each connected plan, as its own program says it."""

import asyncio
import json
import sys
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from atlas.harness import claude_subscription, codex_app_server, codex_subscription, plan_usage
from atlas.store import model_keys
from atlas.store import subscription_waterfall as waterfall_store
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.fakes import fake_codex
from tests.fakes.fake_codex import FakeCodex

FAR = 4_000_000_000
# Claude Code 2.1.333's answer, cut to what Atlas reads and one limit it doesn't know.
SAID: dict[str, Any] = {
    "subscription_type": "max",
    "rate_limits_available": True,
    "rate_limits": {
        "five_hour": {"utilization": 12, "resets_at": "2096-10-02T07:06:40+00:00"},
        "seven_day": {"utilization": 54, "resets_at": "2096-10-02T07:06:40+00:00"},
        "cedar_ember": {"utilization": 99, "resets_at": None},
        "model_scoped": [
            {"display_name": "Fable", "utilization": 27, "resets_at": "2096-10-02T07:06:40+00:00"}
        ],
    },
}
CLAUDE = """#!{python}
import json, sys
with open({log!r}, "a") as fh:
    fh.write(json.dumps(sys.argv[1:]) + "\\n")
asked = json.loads(sys.stdin.readline())
assert asked["request"] == {{"subtype": "get_usage", "skip_behaviors": True}}
said = json.loads({said!r})
if said is not None:
    print("a line that is not JSON")
    print(json.dumps({{"type": "system", "subtype": "status"}}))
    answer = {{"subtype": "success", "request_id": asked["request_id"], "response": said}}
    print(json.dumps({{"type": "control_response", "response": answer}}), flush=True)
"""


class Claude:
    """The user's Claude Code, which answers `get_usage` with `said`; None: it ends silently."""

    def __init__(self, folder: Path) -> None:
        self.program, self._log = folder / "claude", folder / "asked.jsonl"
        self.says(SAID)

    def says(self, said: dict[str, Any] | None) -> None:
        body = CLAUDE.format(python=sys.executable, log=str(self._log), said=json.dumps(said))
        self.program.write_text(body)
        self.program.chmod(0o755)

    @property
    def times_asked(self) -> int:
        return len(self._log.read_text().splitlines()) if self._log.exists() else 0


@pytest.fixture
def claude(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Claude]:
    folder = tmp_path / "bin"
    folder.mkdir()
    made = Claude(folder)
    monkeypatch.setattr(claude_subscription, "users_claude", lambda: made.program)
    plan_usage.forget_readings()
    yield made
    plan_usage.forget_readings()


@pytest.fixture
def codex(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeCodex]:
    program = fake_codex.codex_program(tmp_path / "bin2")
    monkeypatch.setattr(codex_subscription, "users_codex", lambda: program)
    made = FakeCodex()
    made.rate_limits = {
        "primary": {"usedPercent": 81, "windowDurationMins": 10080, "resetsAt": FAR},
        "secondary": {"usedPercent": 6, "windowDurationMins": 300, "resetsAt": FAR},
    }
    codex_app_server.use_server(made.start)
    yield made
    codex_app_server.use_server(None)


def _connect(*names: str) -> None:
    with closing(connect()) as database:
        if names:
            model_keys.choose_subscription(database, "claude", now=1.0)
        if "chatgpt" in names:
            spec = waterfall_store.SubscriptionSpec("chatgpt")
            waterfall_store.save_backup(database, spec, now=2.0)


def _limits(plan: dict[str, Any]) -> list[tuple[str, float]]:
    return [
        (
            f"{each['label']}, {each['model']}" if each["model"] else each["label"],
            each["used_percent"],
        )
        for each in plan["windows"]
    ]


def test_each_connected_plan_says_how_much_of_it_is_used(
    rpc: Rpc, claude: Claude, codex: FakeCodex
) -> None:
    _connect("claude", "chatgpt")

    first, second = rpc.call("model_key.usage", {})["plans"]

    assert (first["name"], first["role"]) == ("claude", "primary")
    assert _limits(first) == [
        ("5-hour limit", 12),
        ("Weekly limit", 54),
        ("Weekly limit, Fable", 27),
    ]
    assert first["windows"][0]["resets_at"] == FAR
    assert (second["name"], second["role"]) == ("chatgpt", "backup")
    assert _limits(second) == [("5-hour limit", 6), ("Weekly limit", 81)]
    assert first["read_at"] is not None and first["limited_until"] is None


def test_asked_again_within_a_minute_the_last_reading_answers(
    rpc: Rpc, claude: Claude, monkeypatch: pytest.MonkeyPatch
) -> None:
    _connect("claude")
    rpc.call("model_key.usage", {})
    rpc.call("model_key.usage", {})
    assert claude.times_asked == 1

    monkeypatch.setattr(plan_usage, "FRESH_SECONDS", 0.0)
    rpc.call("model_key.usage", {})
    assert claude.times_asked == 2


@pytest.mark.parametrize(
    "said",
    [
        None,
        {"rate_limits_available": False, "rate_limits": None},
        {"rate_limits": "a shape Atlas never saw"},
    ],
)
def test_a_plan_that_cannot_say_shows_no_figure(
    rpc: Rpc, claude: Claude, said: dict[str, Any] | None
) -> None:
    _connect("claude")
    claude.says(said)

    plan = rpc.call("model_key.usage", {})["plans"][0]

    assert plan["windows"] == [] and plan["read_at"] is None


def test_the_last_reading_stands_with_its_own_time_when_the_program_stops_answering(
    rpc: Rpc, claude: Claude, monkeypatch: pytest.MonkeyPatch
) -> None:
    _connect("claude")
    before = rpc.call("model_key.usage", {})["plans"][0]
    monkeypatch.setattr(plan_usage, "FRESH_SECONDS", 0.0)
    claude.says(None)

    assert rpc.call("model_key.usage", {})["plans"][0] == before


def test_a_limit_past_its_reset_is_not_shown_as_used(rpc: Rpc, claude: Claude) -> None:
    _connect("claude")
    gone = {"utilization": 100, "resets_at": "2001-01-01T00:00:00+00:00"}
    week = SAID["rate_limits"]["seven_day"]
    claude.says({"rate_limits": {"five_hour": gone, "seven_day": week}})

    assert _limits(rpc.call("model_key.usage", {})["plans"][0]) == [("Weekly limit", 54)]


def test_one_plan_that_fails_leaves_the_others_reading(
    rpc: Rpc, claude: Claude, codex: FakeCodex
) -> None:
    _connect("claude", "chatgpt")
    codex.rate_limits = None

    first, second = rpc.call("model_key.usage", {})["plans"]

    assert len(first["windows"]) == 3 and second["windows"] == []


def test_a_coding_programs_plan_is_read_though_no_chat_runs_on_it(
    rpc: Rpc, claude: Claude, codex: FakeCodex
) -> None:
    _connect("claude")

    plans = rpc.call("model_key.usage", {"programs": ["claude", "chatgpt"]})["plans"]

    assert [(each["name"], each["role"]) for each in plans] == [
        ("claude", "primary"),
        ("chatgpt", "program"),
    ]


def test_with_no_plan_nothing_is_started(rpc: Rpc, claude: Claude) -> None:
    assert rpc.call("model_key.usage", {}) == {"plans": [], "key": None}
    assert claude.times_asked == 0


def test_a_plan_atlas_met_the_limit_of_says_until_when(rpc: Rpc, claude: Claude) -> None:
    _connect("claude")
    with closing(connect()) as database:
        waterfall_store.record_cooldown(
            database, "claude", now=FAR - 60.0, resets_at=float(FAR), reason="rate_limit"
        )

    assert rpc.call("model_key.usage", {})["plans"][0]["limited_until"] == FAR


def test_the_users_own_key_says_what_it_spent_today(rpc: Rpc) -> None:
    with closing(connect()) as database:
        key = SecretStr("AIza-made-up-key-for-a-test-000000000")
        model_keys.save(database, "gemini", "gemini-3.8-flash", key, now=1.0)

    assert rpc.call("model_key.usage", {})["key"] == {
        "shown": "Gemini",
        "today_usd": 0.0,
        "daily_cap_usd": None,
    }


@pytest.mark.parametrize(
    ("minutes", "label"),
    [(300, "5-hour limit"), (10080, "Weekly limit"), (43200, "30-day limit"), (None, "Limit")],
)
def test_a_codex_limit_is_named_for_how_long_it_lasts(minutes: int | None, label: str) -> None:
    window = {"usedPercent": 3, "windowDurationMins": minutes, "resetsAt": None}
    found = plan_usage.codex_windows({"rateLimits": {"primary": window, "secondary": None}})
    assert found is not None and [each.label for each in found] == [label]


def test_asked_twice_at_once_the_program_is_started_once(claude: Claude) -> None:
    async def both() -> list[plan_usage.Reading | None]:
        reads = [plan_usage.read("claude", "program", now=lambda: 1.0) for _ in range(4)]
        return list(await asyncio.gather(*reads))

    found = asyncio.run(both())

    assert claude.times_asked == 1
    assert found[0] is not None and found.count(found[0]) == 4


def test_another_accounts_figures_go_with_it(rpc: Rpc, claude: Claude, codex: FakeCodex) -> None:
    _connect("claude", "chatgpt")
    rpc.call("model_key.usage", {})
    claude.says(None)
    rpc.call("model_key.swap_subscriptions", {"request_key": "k"})

    plans = rpc.call("model_key.usage", {})["plans"]
    assert next(each for each in plans if each["name"] == "claude")["windows"] == []


def test_claude_usage_handles_malformed_brace_lines_numeric_resets_and_empty_limits(
    rpc: Rpc, claude: Claude, monkeypatch: pytest.MonkeyPatch
) -> None:
    _connect("claude")
    broken_then_valid = f"""#!{sys.executable}
import json, sys
asked = json.loads(sys.stdin.readline())
print("{{not valid json")
answer = {{"subtype": "success", "request_id": asked["request_id"], "response": {{
    "rate_limits": {{"five_hour": {{"utilization": 33, "resets_at": {FAR}}}}}
}}}}
print(json.dumps({{"type": "control_response", "response": answer}}), flush=True)
"""
    claude.program.write_text(broken_then_valid)
    claude.program.chmod(0o755)

    plan = rpc.call("model_key.usage", {})["plans"][0]
    assert _limits(plan) == [("5-hour limit", 33.0)]
    assert plan["windows"][0]["resets_at"] == float(FAR)

    monkeypatch.setattr(plan_usage, "FRESH_SECONDS", 0.0)
    plan_usage.forget_readings()
    claude.says({"rate_limits": {}})
    empty = rpc.call("model_key.usage", {})["plans"][0]
    assert empty["windows"] == [] and empty["read_at"] is None


def test_codex_windows_tolerates_snake_case_and_iso_resets_from_newer_cli() -> None:
    said = {
        "rate_limits": {
            "primary": {
                "used_percent": 25,
                "window_duration_mins": 300,
                "resets_at": "2096-10-02T07:06:40+00:00",
            },
            "secondary": {
                "used_percent": 60,
                "window_duration_mins": 10080,
                "resets_at": FAR,
            },
        }
    }
    found = plan_usage.codex_windows(said)
    assert found is not None
    assert [(w.label, w.used_percent, w.resets_at) for w in found] == [
        ("5-hour limit", 25.0, float(FAR)),
        ("Weekly limit", 60.0, float(FAR)),
    ]


def test_cached_reading_refreshes_immediately_once_a_window_resets(claude: Claude) -> None:
    now = [100.0]
    claude.says({"rate_limits": {"five_hour": {"utilization": 100, "resets_at": 120.0}}})

    first = asyncio.run(plan_usage.read("claude", "program", now=lambda: now[0]))
    assert first is not None and claude.times_asked == 1

    now[0] = 110.0
    second = asyncio.run(plan_usage.read("claude", "program", now=lambda: now[0]))
    assert second == first and claude.times_asked == 1

    now[0] = 125.0
    claude.says({"rate_limits": {"five_hour": {"utilization": 5, "resets_at": 500.0}}})
    third = asyncio.run(plan_usage.read("claude", "program", now=lambda: now[0]))
    assert claude.times_asked == 2
    assert third is not None and third.windows[0].used_percent == 5.0
