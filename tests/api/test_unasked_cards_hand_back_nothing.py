"""A card of work nobody asked for (a Wake-up, an Open item's check) hands the user nothing to do
by hand: what it could do it does, what needs the user's yes is that action's own card, a missing
connection is its Connect card, and a decision only they can make is a question. A card that says
"close it in Linear" or "connect GitHub and I'll …" is refused for the run to do it or say what
blocks it. Live 2026-11-15, every Your move line a Wake-up wrote handed work back (runs
`2026-11-14-23-39-18-75358`, `2026-11-14-23-47-49-86892`, `2026-11-15-00-00-34-6419`)."""

import time

from fastapi.testclient import TestClient

from tests.api.atlas_card_results import RESULT, settled
from tests.api.open_item_cards import an_open_item
from tests.api.rpc import Json, Rpc
from tests.api.test_atlas_card_contract import refusals, routine_run
from tests.api.test_cards_belong_to_open_items import wake_up
from tests.api.test_linear_events import ambient, body, post
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import HANG_GUARD

HAND_BACK = (
    "If you want it off the board, you'd need to close ENG-42 in Linear or add a Done state first."
)
# Clay takes a key, so this Atlas can always connect it; HubSpot needs a sign-in it lacks here.
CONNECT_CLAY = (
    "Three new prospects hired a sales lead. If you want their emails, connect Clay and I'll "
    "find them."
)
NEED = "Connect Clay so Atlas can find the three new prospects' work emails."
CONNECT_HUBSPOT = (
    "Three new prospects hired a sales lead. Connect HubSpot and I'll check which are deals."
)


def blocked(rpc: Rpc) -> Json:
    """The card whose work waits on the user's fix, once there is one."""
    deadline = time.monotonic() + HANG_GUARD
    while True:
        cards = rpc.call("execution.list")["cards"]
        found = [card for card in cards if card["task"]["wait_reason"] == "blocked"]
        if found:
            return found[0]
        assert time.monotonic() < deadline, [card["stuck_reason"] for card in cards]
        time.sleep(0.02)


def test_a_wake_ups_card_with_a_move_for_the_user_is_refused_until_it_has_none(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    item = an_open_item()
    fake_openai.reply(
        ToolCall("PublishResultCard", {**RESULT, "open_item": item, "your_move": HAND_BACK})
    )
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "open_item": item}))

    card = wake_up(rpc, browser, "one", time.time())

    [refused] = refusals(fake_openai)
    assert "your_move" in refused
    assert "do it now" in refused and "stuck_fix connect" in refused
    assert "AskUserQuestion" in refused
    assert (card["communication"], card["your_move"]) == (RESULT["text"], "")


def test_a_wake_up_blocked_on_a_connection_says_so_with_the_connect_card(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    item = an_open_item()
    fake_openai.reply(
        ToolCall("PublishResultCard", {**RESULT, "open_item": item, "text": CONNECT_CLAY})
    )
    stuck = {"stuck_reason": NEED, "stuck_fix": "connect", "connector": "clay"}
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "open_item": item, **stuck}))

    assert post(browser, body(when=time.time()), delivery="one").status_code == 200
    card = blocked(rpc)

    [refused] = refusals(fake_openai)
    assert "Clay" in refused and "stuck_fix connect" in refused and "clay" in refused
    assert (card["stuck_reason"], card["stuck_fix"], card["stuck_connector"]) == (
        NEED,
        "connect",
        "clay",
    )
    assert card["needs_you"] is True


def test_a_wake_up_never_asks_to_connect_an_app_this_atlas_cant_connect(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    item = an_open_item()
    fake_openai.reply(
        ToolCall("PublishResultCard", {**RESULT, "open_item": item, "text": CONNECT_HUBSPOT})
    )
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "open_item": item}))

    card = wake_up(rpc, browser, "one", time.time())

    [refused] = refusals(fake_openai)
    assert "can't connect HubSpot" in refused and "leave the ask out" in refused
    assert (card["communication"], card["stuck_reason"]) == (RESULT["text"], None)


def test_a_routines_run_the_user_set_up_keeps_its_move_for_the_user(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    move = "Call the three heads of sales this week, Acme first."
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "your_move": move}))

    card = settled(rpc, routine_run(rpc))

    assert refusals(fake_openai) == []
    assert card["your_move"] == move
