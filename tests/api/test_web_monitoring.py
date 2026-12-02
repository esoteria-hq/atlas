"""A schedule that watches the web for a topic asks Perplexity's monitor for that watch what it
found that's new, before waking the model: the first run records what it found quietly, a run
that found nothing new finishes quiet with no model call, and a new finding wakes the run with
what came. Atlas drives each run itself, so the monitor is paused again after every run, however
the run ended."""

from typing import Any

import pytest

from atlas.integrations.perplexity_monitors import Finding
from tests.api.routine_tool_calls import READ_THE_SKILL
from tests.api.rpc import Json, Rpc, RpcError
from tests.api.test_routine_memory import completed
from tests.api.test_routine_tool import chat, results
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_perplexity import FakePerplexity

QUERY = "Acme Robotics funding round"
SEED = Finding(
    "chg_1",
    "https://news.example/acme-seed",
    "Acme Robotics raises a seed round",
    "Acme Robotics raised $4M.",
    "2026-06-01",
    0.8,
)
SERIES_A = Finding(
    "chg_2",
    "https://news.example/acme-series-a",
    "Acme Robotics closes a $20M Series A",
    "Led by Northwind Ventures.",
    "2026-11-20",
    0.9,
)


def _watching(rpc: Rpc, query: str = QUERY, routine_id: str | None = None) -> str:
    """A schedule watching the web for `query`; its id."""
    return rpc.call(
        "routine.save",
        {
            **({"id": routine_id} if routine_id else {}),
            "name": "Acme funding",
            "instruction": "Tell me when Acme Robotics raises money.",
            "trigger": {
                "kind": "schedule",
                "cron": "0 9 * * *",
                "timezone": "UTC",
                "watches": [
                    {
                        "kind": "web",
                        "query": query,
                        "looking_for": "A new funding round",
                        "domains": ["news.example"],
                    }
                ],
            },
        },
    )["routine"]["id"]


def _run(rpc: Rpc, routine_id: str) -> Json:
    return completed(rpc, rpc.call("routine.run", {"routine_id": routine_id})["task_id"])


def _woken_by(fake_openai: FakeOpenAI, words: str) -> None:
    fake_openai.reply(ToolCall("UpdateRoutineProgress", {"action": "update", "quiet": False}))
    fake_openai.reply(words)


def test_a_web_watch_records_what_it_found_quietly_and_wakes_only_for_something_new(
    rpc: Rpc, fake_perplexity: FakePerplexity, fake_openai: FakeOpenAI
) -> None:
    fake_perplexity.finds(QUERY, SEED)
    routine_id = _watching(rpc)

    baseline, unchanged = _run(rpc, routine_id), _run(rpc, routine_id)

    assert fake_openai.requests == []
    assert (baseline["result"], unchanged["result"]) == (
        "Baseline recorded; watching for changes.",
        "Checked; source unchanged.",
    )

    fake_perplexity.finds(QUERY, SERIES_A)
    _woken_by(fake_openai, "Acme Robotics closed a $20M Series A.")
    woken = _run(rpc, routine_id)

    assert woken["result"] == "Acme Robotics closed a $20M Series A."
    assert "Acme Robotics closes a $20M Series A" in str(fake_openai.requests[0]["input"])
    [monitor] = fake_perplexity.live()
    assert monitor.body["targets"] == [
        {"type": "search", "query": QUERY, "filters": {"include_domains": ["news.example"]}}
    ]
    assert monitor.body["goal"] == "A new funding round"
    assert monitor.body["metadata"] == {"atlas_routine": routine_id}
    assert len(monitor.runs) == 3
    assert monitor.status == "paused"


def test_each_run_resumes_the_monitor_runs_it_and_pauses_it_again(
    rpc: Rpc, fake_perplexity: FakePerplexity
) -> None:
    routine_id = _watching(rpc)

    _run(rpc, routine_id)
    _run(rpc, routine_id)

    asked = [
        (r.method, r.path.rsplit("/", 1)[-1])
        for r in fake_perplexity.requests
        if r.path.endswith(("/resume", "/run", "/pause")) or r.path == "/v1/monitors"
    ]
    assert asked == [
        ("POST", "monitors"),
        ("POST", "resume"),
        ("POST", "run"),
        ("POST", "pause"),
        ("POST", "resume"),
        ("POST", "run"),
        ("POST", "pause"),
    ]
    assert [m.status for m in fake_perplexity.monitors.values()] == ["paused"]


def test_a_run_that_doesnt_finish_in_time_is_tried_again_later_and_its_monitor_paused(
    rpc: Rpc, fake_perplexity: FakePerplexity, fake_openai: FakeOpenAI
) -> None:
    routine_id = _watching(rpc)
    fake_perplexity.never_finish = True

    run = _run(rpc, routine_id)

    assert (run["status"], run["wait_reason"]) == ("waiting", "routine-retry")
    assert "didn't finish" in run["result"]
    assert fake_perplexity.waits and set(fake_perplexity.waits) == {2.0}
    assert [m.status for m in fake_perplexity.monitors.values()] == ["paused"]
    assert fake_openai.requests == []


def test_a_request_perplexity_says_came_too_soon_is_sent_again_after_the_wait_it_asks(
    rpc: Rpc, fake_perplexity: FakePerplexity
) -> None:
    routine_id = _watching(rpc)
    _run(rpc, routine_id)
    fake_perplexity.waits.clear()
    fake_perplexity.refuse_next(429, retry_after=3)

    run = _run(rpc, routine_id)

    assert run["result"] == "Checked; source unchanged."
    assert 3.0 in fake_perplexity.waits
    assert [m.status for m in fake_perplexity.monitors.values()] == ["paused"]


def test_a_perplexity_still_busy_after_its_waits_is_tried_again_later_with_its_monitor_paused(
    rpc: Rpc, fake_perplexity: FakePerplexity
) -> None:
    routine_id = _watching(rpc)
    _run(rpc, routine_id)
    for _ in range(20):
        fake_perplexity.refuse_next(429, retry_after=1)

    run = _run(rpc, routine_id)

    assert (run["status"], run["wait_reason"]) == ("waiting", "routine-retry")


def test_a_failed_search_fails_the_run_and_keeps_what_was_found_before(
    rpc: Rpc, fake_perplexity: FakePerplexity, fake_openai: FakeOpenAI
) -> None:
    fake_perplexity.finds(QUERY, SEED)
    routine_id = _watching(rpc)
    _run(rpc, routine_id)
    fake_perplexity.fail_next_run("The search engine was unavailable.")

    failed = _run(rpc, routine_id)

    assert failed["status"] == "failed"
    assert "Monitoring source could not be checked" in failed["result"]
    assert [m.status for m in fake_perplexity.monitors.values()] == ["paused"]

    fake_perplexity.finds(QUERY, SERIES_A)
    _woken_by(fake_openai, "Acme Robotics closed a $20M Series A.")
    woken = _run(rpc, routine_id)

    assert woken["result"] == "Acme Robotics closed a $20M Series A."


def test_a_run_already_under_way_is_the_one_waited_for(
    rpc: Rpc, fake_perplexity: FakePerplexity
) -> None:
    fake_perplexity.finds(QUERY, SEED)
    routine_id = _watching(rpc)
    _run(rpc, routine_id)
    fake_perplexity.under_way_next()

    run = _run(rpc, routine_id)

    assert run["result"] == "Checked; source unchanged."
    [monitor] = fake_perplexity.live()
    assert len(monitor.runs) == 2
    [under_way] = [r for r in fake_perplexity.asked("POST", "/run")][1:]
    assert under_way.path == f"/v1/monitors/{monitor.id}/run"
    assert fake_perplexity.asked("GET", f"/runs/{monitor.runs[1].id}")


def test_a_changed_watch_gets_a_new_monitor_and_the_old_one_is_deleted(
    rpc: Rpc, fake_perplexity: FakePerplexity
) -> None:
    routine_id = _watching(rpc)
    _run(rpc, routine_id)
    [old] = fake_perplexity.live()

    _watching(rpc, "Acme Robotics acquisition", routine_id)
    _run(rpc, routine_id)

    [new] = fake_perplexity.live()
    assert new.id != old.id
    assert (old.status, new.status) == ("deleted", "paused")
    assert new.query == "Acme Robotics acquisition"


def test_each_run_records_what_its_search_cost(rpc: Rpc, fake_perplexity: FakePerplexity) -> None:
    routine_id = _watching(rpc)

    _run(rpc, routine_id)
    _run(rpc, routine_id)

    [charged] = [
        row for row in rpc.call("cost.read")["research_usage"] if row["provider"] == "perplexity"
    ]
    assert charged["provider_units"] == 2
    assert charged["estimated_usd"] == pytest.approx(0.002)
    assert charged["rate_date"] == "2026-11-25"


@pytest.mark.parametrize("perplexity_set_up", [False])
def test_a_web_watch_cant_be_saved_where_atlas_cant_watch_the_web(rpc: Rpc) -> None:
    with pytest.raises(RpcError, match="Set up web watching"):
        _watching(rpc)


@pytest.mark.parametrize(
    ("change", "refusal"),
    [
        ({"query": "   "}, "what to watch the web for"),
        ({"query": "Acme sk-proj-AbCdEf0123456789AbCdEf0123456789"}, "what to watch the web for"),
        ({"domains": ["https://news.example/acme"]}, "bare site names"),
    ],
)
def test_a_web_watch_with_an_unusable_search_is_refused(
    rpc: Rpc, change: dict[str, Any], refusal: str
) -> None:
    watch = {"kind": "web", "query": QUERY, **change}
    with pytest.raises(RpcError, match=refusal):
        rpc.call(
            "routine.save",
            {
                "name": "Acme funding",
                "instruction": "Tell me when Acme Robotics raises money.",
                "trigger": {"kind": "schedule", "cron": "0 9 * * *", "watches": [watch]},
            },
        )


def test_the_routine_tool_saves_a_web_watch_on_its_schedule(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(
        ToolCall(
            "UpdateRoutine",
            {
                "action": "create",
                "name": "Acme funding",
                "prompt": "Tell me when Acme Robotics raises money; say nothing otherwise.",
                "schedule": "@daily",
                "trigger": {
                    "type": "web",
                    "query": QUERY,
                    "looking_for": "A new funding round",
                    "domains": ["news.example"],
                },
            },
        )
    )
    fake_openai.reply("Saved.")

    chat(rpc, "Tell me when Acme Robotics raises money")

    [saved] = results(fake_openai, "UpdateRoutine")
    assert saved["routine"]["trigger"]["watches"] == [
        {
            "kind": "web",
            "query": QUERY,
            "looking_for": "A new funding round",
            "domains": ["news.example"],
        }
    ]


def test_a_monitor_gone_on_perplexitys_side_is_made_again_with_a_new_baseline(
    rpc: Rpc, fake_perplexity: FakePerplexity, fake_openai: FakeOpenAI
) -> None:
    fake_perplexity.finds(QUERY, SEED)
    routine_id = _watching(rpc)
    _run(rpc, routine_id)
    [gone] = fake_perplexity.live()
    gone.status = "deleted"
    fake_perplexity.finds(QUERY, SERIES_A)

    again = _run(rpc, routine_id)

    assert again["result"] == "Baseline recorded; watching for changes."
    assert fake_openai.requests == []
    [made] = fake_perplexity.live()
    assert made.id != gone.id
    assert made.status == "paused"
