"""Info cards shown by id (docs/adr/2026-11-07-info-cards-show-by-id.md)."""

import json
from collections.abc import Iterator

import httpx
import pytest

from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from tests.api.rep_client import rep_client
from tests.api.rpc import Json, Rpc
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation, prompt_sent
from tests.fakes.side_calls import is_side_call

_LEAD = "One launch stands out."
_LINE = "- [Launch](https://news.ycombinator.com/item?id=42) · Hacker News"
_CARD = {
    "kind": "headline",
    "title": "Launch",
    "source": "Hacker News",
    "url": "https://news.ycombinator.com/item?id=42",
    "published_at": 100.0,
    "why": None,
}


@pytest.fixture
def hacker_news(fake_openai: FakeOpenAI) -> Iterator[Rpc]:
    def answer(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "hn.algolia.com", request.url
        hits = [{"objectID": "42", "title": "Launch", "created_at_i": 100}]
        return httpx.Response(200, json={"hits": hits, "page": 0, "nbPages": 1})

    providers = Providers(public_http=httpx.AsyncClient(transport=httpx.MockTransport(answer)))
    app = create_app(providers=providers, openai=fake_openai.client(), learn_your_voice=False)
    with rep_client(app) as browser, browser.websocket_connect("/ws") as websocket:
        rpc = Rpc(websocket)
        rpc.call("research.enable", {"source": "hacker_news", "enabled": True})
        yield rpc


def _output(body: Json, call_id: str) -> Json:
    return json.loads(
        next(
            item["output"]
            for item in conversation(body)
            if item.get("call_id") == call_id and item["type"] == "function_call_output"
        )
    )


def _found(fake_openai: FakeOpenAI) -> None:
    fake_openai.reply(ToolCall("SearchHackerNews", {"query": "Launch"}, call_id="find"))


def _card_id(body: Json) -> str:
    return str(_output(body, "find")["items"][0]["card"])


def test_a_story_the_search_found_shows_as_its_card_under_the_message_listing_its_id(
    hacker_news: Rpc, fake_openai: FakeOpenAI
) -> None:
    _found(fake_openai)
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            lambda body: {"content": _LEAD, "cards": [_card_id(body)], "end_turn": True},
            call_id="send",
        )
    )
    session = hacker_news.call("session.create")["session_id"]

    events = hacker_news.submit(session, "Anything new about launches on Hacker News?")

    sent = {tool["name"] for tool in fake_openai.requests[0]["tools"]}
    assert {"SearchHackerNews", "ListHackerNewsStories", "ReadFeed"} <= sent
    assert not {"SearchReddit", "ListSubredditPosts"} & sent
    described = {tool["name"]: tool["description"] for tool in fake_openai.requests[0]["tools"]}
    for name in ("SearchHackerNews", "ListHackerNewsStories", "ReadFeed"):
        assert "pick and rank the stories yourself" in described[name], name
    found = _output(fake_openai.requests[1], "find")
    assert len(found["items"][0]["card"]) == 5
    assert "list its id in SendToUser cards" in found["cards"]
    [sent] = [e["payload"] for e in events if e["type"] == "message.sent"]
    assert sent["content"] == f"{_LEAD}\n\n{_LINE}"
    assert sent["cards_at"] == len(f"{_LEAD}\n\n")
    [shown] = [e["payload"] for e in events if e["type"] == "info_cards.shown"]
    assert (shown["tool_call_id"], shown["cards"]) == ("send", [_CARD])
    assert events[-1]["payload"]["text"] == f"{_LEAD}\n\n{_LINE}"
    history = hacker_news.call("session.history", {"session_id": session})["messages"]
    parts = [part for message in history for part in message["parts"]]
    [message] = [part for part in parts if part["kind"] == "message"]
    assert (message["content"], message["cards_at"]) == (sent["content"], sent["cards_at"])
    [stored] = [part for part in parts if part["kind"] == "info_cards"]
    assert (stored["tool_call_id"], stored["cards"]) == ("send", [_CARD])


def test_a_message_that_restates_its_card_is_refused_and_nothing_is_sent(
    hacker_news: Rpc, fake_openai: FakeOpenAI
) -> None:
    _found(fake_openai)
    restated = "Launch is on Hacker News: https://news.ycombinator.com/item?id=42."
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            lambda body: {"content": restated, "cards": [_card_id(body)], "end_turn": True},
            call_id="send",
        )
    )
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            lambda body: {"content": _LEAD, "cards": [_card_id(body)], "end_turn": True},
            call_id="again",
        )
    )
    session = hacker_news.call("session.create")["session_id"]

    events = hacker_news.submit(session, "Anything new about launches on Hacker News?")

    refused = _output(fake_openai.requests[-1], "send")
    assert "restates what a card in cards already shows" in refused["error"]
    assert "nothing was sent" in refused["error"]
    assert [e["payload"]["tool_call_id"] for e in events if e["type"] == "message.sent"] == [
        "again"
    ]
    assert [e["payload"]["cards"] for e in events if e["type"] == "info_cards.shown"] == [[_CARD]]


def test_a_card_found_on_an_earlier_turn_shows_on_a_later_one(
    hacker_news: Rpc, fake_openai: FakeOpenAI
) -> None:
    _found(fake_openai)
    fake_openai.reply(ToolCall("SendToUser", {"content": "Found one.", "end_turn": True}))
    session = hacker_news.call("session.create")["session_id"]
    hacker_news.submit(session, "Anything new about launches on Hacker News?")
    found = _output(fake_openai.requests[1], "find")
    assert "later turns of this chat" in found["cards"]
    old = str(found["items"][0]["card"])
    fake_openai.reply(
        ToolCall("SendToUser", {"content": _LEAD, "cards": [old], "end_turn": True}, call_id="late")
    )

    events = hacker_news.submit(session, "Show me that one as a card.")

    assert [e["payload"]["cards"] for e in events if e["type"] == "info_cards.shown"] == [[_CARD]]


def _child(body: Json) -> bool:
    return "Your assignment:" in prompt_sent(body)


def _parent(body: Json) -> bool:
    return not _child(body) and not is_side_call(body)


def test_the_turn_a_subagents_report_resumes_shows_the_cards_found_before_it(
    hacker_news: Rpc, fake_openai: FakeOpenAI
) -> None:
    child = Hold()
    fake_openai.reply(
        ToolCall("SearchHackerNews", {"query": "Launch"}, call_id="find"), when=_parent
    )
    ranking = {"subagent_type": "executor", "description": "Rank", "prompt": "Rank the launches"}
    fake_openai.reply(ToolCall("Task", ranking), when=_parent)
    fake_openai.reply("Ranking them now.", when=_parent)
    fake_openai.reply(child, "Launch ranks first.", when=_child)
    session = hacker_news.call("session.create")["session_id"]
    hacker_news.submit(session, "What are the top launches on Hacker News?")

    fake_openai.reply(
        ToolCall(
            "SendToUser",
            lambda body: {"content": _LEAD, "cards": [_card_id(body)], "end_turn": True},
            call_id="send",
        ),
        when=_parent,
    )
    child.release()
    delivered = hacker_news.events_until_complete(session_id=session)

    assert [e["payload"]["cards"] for e in delivered if e["type"] == "info_cards.shown"] == [
        [_CARD]
    ]
