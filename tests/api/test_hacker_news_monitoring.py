"""A schedule that watches a Hacker News story or topic compares public evidence before waking the
model; a routine's run may use any research tool, as a chat may."""

import httpx
import pytest

from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from tests.api.rep_client import rep_client
from tests.api.rpc import Json, Rpc
from tests.api.test_routine_memory import completed
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_tavily import FakeTavily


def test_hacker_news_story_baseline_and_unchanged_checks_stay_quiet(
    fake_openai: FakeOpenAI,
) -> None:
    state = {"comment": "No buying signal yet."}

    def answer(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "hacker-news.firebaseio.com"
        if request.url.path == "/v0/item/42.json":
            return httpx.Response(
                200, json={"id": 42, "type": "story", "title": "Launch", "kids": [43]}
            )
        assert request.url.path == "/v0/item/43.json"
        return httpx.Response(
            200,
            json={"id": 43, "type": "comment", "parent": 42, "text": state["comment"], "time": 100},
        )

    providers = Providers(public_http=httpx.AsyncClient(transport=httpx.MockTransport(answer)))
    with (
        rep_client(
            create_app(
                providers=providers,
                openai=fake_openai.client(),
                learn_your_voice=False,
            )
        ) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        rpc.call("research.enable", {"source": "hacker_news", "enabled": True})
        routine = rpc.call(
            "routine.save",
            {
                "name": "HN launch signals",
                "instruction": (
                    "Investigate relevant buying signals in this HN story and report requests "
                    "for a sales demo"
                ),
                "trigger": {
                    "kind": "schedule",
                    "cron": "0 9 * * *",
                    "timezone": "UTC",
                    "watches": [
                        {
                            "kind": "hacker_news",
                            "story_or_topic": "story",
                            "value": "42",
                            "limit": 30,
                        }
                    ],
                },
            },
        )["routine"]
        completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
        completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
        assert fake_openai.requests == []
        assert rpc.call("execution.list")["cards"] == []
        state["comment"] = "Can Acme give us a sales demo?"
        from tests.fakes.fake_openai import ToolCall

        fake_openai.reply(ToolCall("UpdateRoutineProgress", {"action": "update", "quiet": False}))
        fake_openai.reply("New demo request in HN comment 43.")
        result = completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
        assert result["result"] == "New demo request in HN comment 43."
        assert "Can Acme give us a sales demo?" in str(fake_openai.requests[0])
        completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
        assert len(fake_openai.requests) == 2
        assert len(rpc.call("execution.list")["cards"]) == 1


def test_hn_topic_monitor_reads_newest_items_with_a_bounded_lookback(
    fake_openai: FakeOpenAI,
) -> None:
    requests: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"hits": [], "nbPages": 0})

    providers = Providers(public_http=httpx.AsyncClient(transport=httpx.MockTransport(answer)))
    with (
        rep_client(
            create_app(
                providers=providers,
                openai=fake_openai.client(),
                learn_your_voice=False,
            )
        ) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        rpc.call("research.enable", {"source": "hacker_news", "enabled": True})
        routine = rpc.call(
            "routine.save",
            {
                "name": "HN topic",
                "instruction": "Find demo requests",
                "trigger": {
                    "kind": "schedule",
                    "cron": "*/15 * * * *",
                    "timezone": "UTC",
                    "watches": [
                        {
                            "kind": "hacker_news",
                            "story_or_topic": "topic",
                            "value": "Acme",
                            "lookback_seconds": 86400,
                        }
                    ],
                },
            },
        )["routine"]
        completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
        assert requests[0].url.path == "/api/v1/search_by_date"
        assert requests[0].url.params["numericFilters"].startswith("created_at_i>")
        assert fake_openai.requests == []


def test_a_watching_schedule_faster_than_15_minutes_needs_the_users_explicit_ask(
    rpc: Rpc,
) -> None:
    import pytest

    from tests.api.rpc import RpcError

    rpc.call("research.enable", {"source": "hacker_news", "enabled": True})
    trigger: Json = {
        "kind": "schedule",
        "cron": "*/5 * * * *",
        "timezone": "UTC",
        "watches": [{"kind": "hacker_news", "story_or_topic": "story", "value": "42"}],
    }
    definition: Json = {
        "name": "HN polling",
        "instruction": "Research relevant HN changes",
        "trigger": trigger,
    }
    with pytest.raises(RpcError, match="15 minutes"):
        rpc.call("routine.save", definition)
    trigger["research_poll_seconds"] = 300
    saved = rpc.call("routine.save", definition)["routine"]
    assert saved["trigger"]["research_poll_seconds"] == 300


def test_a_schedule_that_watches_nothing_may_run_every_five_minutes(rpc: Rpc) -> None:
    saved = rpc.call(
        "routine.save",
        {
            "name": "Inbox sweep",
            "instruction": "Look over the inbox for anything new from customers",
            "trigger": {"kind": "schedule", "cron": "*/5 * * * *", "timezone": "UTC"},
        },
    )["routine"]
    assert saved["trigger"]["cron"] == "*/5 * * * *"


def test_a_routines_run_may_search_the_web_though_it_names_no_research_tool(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_tavily: FakeTavily, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.api.tool_runs import tool_output
    from tests.fakes.fake_openai import ToolCall

    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test-key")
    rpc.call("research.enable", {"source": "hacker_news", "enabled": True})
    routine = rpc.call(
        "routine.save",
        {
            "name": "HN only",
            "instruction": "Read HN",
            "trigger": {"kind": "schedule", "cron": "*/15 * * * *", "timezone": "UTC"},
        },
    )["routine"]
    fake_openai.reply(ToolCall("WebSearch", {"query": "Acme"}, call_id="web"))
    fake_openai.reply("Read the web too.")
    completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
    assert "error" not in tool_output(fake_openai, "web")
    assert fake_tavily.requests
