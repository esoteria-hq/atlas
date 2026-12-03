"""A card that tells the user its Open item is over closes that item as it is published
(PublishResultCard's `closes_item`), since publishing ends the run and no close can come after
it. Live runs 2026-11-15-19-19-48-5244 and 2026-11-15-20-14-43-79265: each card said PR #512's
merge ended the watch, and the item stayed open until its Next check. News that ends an item and
joins its card tells that card's work to close it the same way."""

import time
from contextlib import closing

from fastapi.testclient import TestClient

from atlas import paths
from atlas.store import open_items
from atlas.store.db import connect
from tests.api.atlas_card_results import RESULT
from tests.api.open_item_cards import added_item, an_open_item, on_its_item
from tests.api.open_item_writes import file_call
from tests.api.rpc import Rpc
from tests.api.test_atlas_card_contract import refusals
from tests.api.test_cards_belong_to_open_items import wake_up
from tests.api.test_linear_events import ambient, body, post
from tests.api.test_news_joins_a_card import carried_on, said_to_the_model
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.api.tracked_items import TRACKED
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

MERGED = "Rowan merged PR #512 into main at 01:55, so the watch on it is over."
OVER = {**RESULT, "category": "answer", "title": "PR #512 merged", "text": MERGED}


def status(item: str) -> str:
    with closing(connect()) as database:
        found = open_items.get(database, item)
        assert found is not None
        return found.status


def test_a_card_saying_its_item_is_over_closes_it_as_it_is_published(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    item = an_open_item("pr-512", "Watch PR #512 until it merges.")
    fake_openai.reply(
        ToolCall("PublishResultCard", {**OVER, "open_item": item, "closes_item": "done"})
    )

    card = wake_up(rpc, browser, "one", time.time())

    assert refusals(fake_openai) == []
    assert card["communication"] == MERGED
    assert status(item) == "fulfilled"
    assert f"(id: {item})" in paths.closed_items_file().read_text()
    assert [shown["id"] for shown in rpc.call("execution.list")["cards"]] == [card["id"]]


def test_closes_item_takes_only_the_ways_an_item_ends(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    item = an_open_item("pr-512", "Watch PR #512 until it merges.")
    fake_openai.reply(
        ToolCall("PublishResultCard", {**OVER, "open_item": item, "closes_item": "merged"})
    )
    fake_openai.reply(ToolCall("PublishResultCard", {**OVER, "open_item": item}))

    wake_up(rpc, browser, "one", time.time())

    assert any("done, not needed or dropped" in error for error in refusals(fake_openai))
    assert status(item) == "open"


def test_news_that_ends_the_item_lets_the_cards_work_close_it_with_its_card(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(TRACKED)))
    fake_openai.reply(ToolCall("PublishResultCard", on_its_item(RESULT)))
    first = wake_up(rpc, browser, "one", time.time())
    item = added_item(fake_openai.requests[-1])
    fake_openai.reply(
        ToolCall("PublishResultCard", {"join_card": first["id"], "open_item": item, "text": MERGED})
    )
    fake_openai.reply(ToolCall("PublishResultCard", {**OVER, "closes_item": "done"}))

    assert post(browser, body(when=time.time() + 60), delivery="two").status_code == 200
    carried_on(rpc, first["id"], MERGED)

    told = said_to_the_model(fake_openai.requests[-1])
    assert any(MERGED in words and "closes_item" in words for words in told)
    assert status(item) == "fulfilled"


def test_news_never_joins_a_card_of_an_item_this_work_closed(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    """Live run 2026-11-15-21-10-20-66436: the merge's Wake-up closed the watch, then gave the
    merge to the CI card's work, which couldn't publish on the closed item and reopened it."""
    ambient(rpc, browser)
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(TRACKED)))
    fake_openai.reply(ToolCall("PublishResultCard", on_its_item(RESULT)))
    first = wake_up(rpc, browser, "one", time.time())
    item = added_item(fake_openai.requests[-1])
    closing_it = {"action": "close", "id": item, "why": "done", "evidence": MERGED}
    fake_openai.reply(ToolCall("UpdateOpenItems", closing_it))
    fake_openai.reply(
        ToolCall("PublishResultCard", {"join_card": first["id"], "open_item": item, "text": MERGED})
    )
    fake_openai.reply(ToolCall("PublishResultCard", {**OVER, "open_item": item}))

    second = wake_up(rpc, browser, "two", time.time() + 60)

    assert any("closed, so its cards take no more news" in each for each in refusals(fake_openai))
    assert second["communication"] == MERGED
    assert rpc.call("execution.get", {"task_id": first["id"]})["card"]["followups"] == []
    assert status(item) == "fulfilled"


def test_a_card_whose_item_closed_while_news_reached_it_says_how_it_ended(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    """News joined just before another close still reaches the card's work: its card already
    belongs to the item, so it says how the item ended with no reopening."""
    ambient(rpc, browser)
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(TRACKED)))
    fake_openai.reply(ToolCall("PublishResultCard", on_its_item(RESULT)))
    first = wake_up(rpc, browser, "one", time.time())
    item = added_item(fake_openai.requests[-1])
    fake_openai.reply(
        ToolCall("PublishResultCard", {"join_card": first["id"], "open_item": item, "text": MERGED})
    )

    def closed_meanwhile(request: dict[str, object]) -> dict[str, object]:
        with closing(connect()) as database:
            found = open_items.get(database, item)
            assert found is not None
            open_items.change(
                database,
                item,
                found.revision,
                {},
                evidence=MERGED,
                task_id="",
                now=time.time(),
                resolution="fulfilled",
            )
        return {**OVER, "open_item": item}

    fake_openai.reply(ToolCall("PublishResultCard", closed_meanwhile))

    assert post(browser, body(when=time.time() + 60), delivery="two").status_code == 200
    carried_on(rpc, first["id"], MERGED)

    assert refusals(fake_openai) == []
    assert status(item) == "fulfilled"
