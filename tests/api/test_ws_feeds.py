"""Feed setup and requested reads cross the engine RPC and isolated typed cloud boundary."""

import json
from typing import Any

import httpx
import pytest

from atlas.api.app import create_app
from atlas.integrations.cloud_computer import CloudComputer
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc, RpcError
from tests.api.slack_chat import run_tool
from tests.fakes.fake_openai import FakeOpenAI


@pytest.fixture(autouse=True)
def cloud_computer() -> None:
    """The profile names its cloud computer, which reads feeds (Atlas's Chrome reads none)."""
    name_cloud_computer()


def _call(called: str, feed: str) -> tuple[str, dict[str, Any]]:
    """The model's call reading `feed`, naming the tool as `called` says: as it is now, by its old
    name (a stored session's history, a skill's words), or by its old name through the discovery
    bridge. Each reads the feed."""
    arguments = {"feed_id": feed}
    return {
        "by its name": ("ReadFeed", arguments),
        "by its old name": ("feed_read", arguments),
        "by its old name through tool_call": (
            "tool_call",
            {"name": "feed_read", "arguments": arguments},
        ),
        "by its name through CallDynamicTool": (
            "CallDynamicTool",
            {"namespace": "research", "toolName": "ReadFeed", "arguments": arguments},
        ),
    }[called]


@pytest.mark.parametrize(
    "called",
    [
        "by its name",
        "by its old name",
        "by its old name through tool_call",
        "by its name through CallDynamicTool",
    ],
)
def test_added_feed_reads_only_through_the_typed_cloud_route(
    fake_openai: FakeOpenAI, called: str
) -> None:
    requests: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/feeds/read":
            return httpx.Response(
                200,
                json={
                    "url": "https://publisher.example/feed",
                    "title": "Launches",
                    "entries": [
                        {
                            "id": "urn:launch:1",
                            "url": "https://publisher.example/posts/1",
                            "title": "Launch",
                            "text": "Public",
                            "published_at": "2026-10-10T12:00:00Z",
                            "updated_at": "2026-10-11T12:00:00Z",
                        }
                    ],
                    "unchanged": False,
                    "truncated": False,
                    "observed_at": "2026-10-11T13:00:00Z",
                    "etag": '"v1"',
                    "last_modified": None,
                },
            )
        return httpx.Response(200, json={})

    computer = CloudComputer(
        "http://computer.test:8790", "service-private-key", transport=httpx.MockTransport(answer)
    )
    with (
        rep_client(
            create_app(
                cloud_computer=computer,
                openai=fake_openai.client(),
                learn_your_voice=False,
            )
        ) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        added = rpc.call(
            "research.feed_add", {"url": "https://publisher.example/feed", "name": "Launches"}
        )
        feed = added["feed"]["id"]
        assert requests == []
        result = run_tool(fake_openai, rpc, *_call(called, feed))
        assert result["entries"][0]["id"] == "urn:launch:1"
        # In a chat each entry is a headline card the model shows by its id.
        assert len(result["entries"][0]["card"]) == 5
        assert "list its id in SendToUser cards" in result["cards"]
        assert result["provider"] == "Isolated public feed reader"
        assert result["untrusted"]
        assert "service-private-key" not in str(result)
        sent = [r for r in requests if r.url.path == "/feeds/read"]
        assert len(sent) == 1
        assert b'"task_id"' in sent[0].content and b'"epoch"' in sent[0].content
        assert not any(r.url.path.startswith("/browser/") for r in requests)
        assert rpc.call("research.feed_list")["feeds"][0]["observed_at"]


def test_a_watched_feed_baselines_and_unchanged_reads_are_quiet(
    fake_openai: FakeOpenAI,
) -> None:
    from tests.api.test_routine_memory import completed

    state = {"title": "Launch", "etag": '"v1"'}

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/feeds/read":
            import json

            conditional = json.loads(request.content).get("etag") == state["etag"]
            return httpx.Response(
                200,
                json={
                    "url": "https://publisher.example/feed",
                    "title": "Launches",
                    "entries": []
                    if conditional
                    else [
                        {
                            "id": "one",
                            "title": state["title"],
                            "text": "Public",
                            "url": "https://publisher.example/posts/1",
                        }
                    ],
                    "unchanged": conditional,
                    "truncated": False,
                    "observed_at": "2026-10-11T13:00:00Z",
                    "etag": state["etag"],
                    "last_modified": None,
                },
            )
        return httpx.Response(200, json={})

    computer = CloudComputer(
        "http://computer.test:8790", "service-private-key", transport=httpx.MockTransport(answer)
    )
    with (
        rep_client(
            create_app(
                cloud_computer=computer,
                openai=fake_openai.client(),
                learn_your_voice=False,
            )
        ) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        feed = rpc.call(
            "research.feed_add", {"url": "https://publisher.example/feed", "name": "Launches"}
        )["feed"]["id"]
        routine = rpc.call(
            "routine.save",
            {
                "name": "Feed launches",
                "instruction": "Investigate launch changes; report new product launches",
                "trigger": {
                    "kind": "schedule",
                    "cron": "0 9 * * *",
                    "timezone": "UTC",
                    "watches": [{"kind": "feed", "feed_id": feed}],
                },
            },
        )["routine"]
        for _ in range(2):
            completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
        assert fake_openai.requests == []
        state.update(title="New product launch", etag='"v2"')
        fake_openai.reply("New launch in the selected feed.")
        completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
        completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
        assert len(fake_openai.requests) == 1
        assert "New product launch" in str(fake_openai.requests[0])


def test_feed_addresses_keep_their_query_strings_but_never_a_sign_in_or_key(
    fake_openai: FakeOpenAI,
) -> None:
    requests: list[httpx.Request] = []
    youtube = "https://www.youtube.com/feeds/videos.xml?channel_id=UCBR8-60-B28hp2BmDPdntcQ"

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path != "/feeds/read":
            return httpx.Response(200, json={})
        return httpx.Response(
            200,
            json={
                "url": youtube,
                "title": "Channel",
                "entries": [],
                "unchanged": False,
                "truncated": False,
                "observed_at": "2026-10-11T13:00:00Z",
                "etag": None,
                "last_modified": None,
            },
        )

    computer = CloudComputer(
        "http://computer.test:8790", "service-private-key", transport=httpx.MockTransport(answer)
    )
    with (
        rep_client(
            create_app(
                cloud_computer=computer,
                openai=fake_openai.client(),
                learn_your_voice=False,
            )
        ) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        for url in (
            youtube,
            "https://news.google.com/rss/search?q=acme&hl=en-US&gl=US&ceid=US:en",
            "https://publisher.example/?feed=rss2",
        ):
            assert rpc.call("research.feed_add", {"url": url, "name": "Feed"})["feed"]["url"] == url
        for url, said in (
            (
                "https://rep:secret@publisher.example/feed",
                "Use a public HTTPS feed address without a sign-in or a fragment.",
            ),
            (
                "https://publisher.example/feed?token=a1b2c3d4",
                "Use a public feed: this address carries a key or token.",
            ),
            (
                "https://publisher.example/feed?api_key=a1b2c3d4",
                "Use a public feed: this address carries a key or token.",
            ),
        ):
            with pytest.raises(RpcError) as refused:
                rpc.call("research.feed_add", {"url": url, "name": "Private"})
            assert refused.value.message == said
        feed = next(f["id"] for f in rpc.call("research.feed_list")["feeds"] if f["url"] == youtube)
        result = run_tool(fake_openai, rpc, "ReadFeed", {"feed_id": feed})
        assert result["url"] == youtube
        [fetched] = [request for request in requests if request.url.path == "/feeds/read"]
        assert json.loads(fetched.content)["url"] == youtube
